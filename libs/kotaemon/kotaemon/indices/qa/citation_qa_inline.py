import json
import re
import threading
from collections import defaultdict
from dataclasses import dataclass
from typing import Generator

import numpy as np
from openai import APIError

from kotaemon.base import AIMessage, Document, HumanMessage, SystemMessage
from kotaemon.llms import PromptTemplate

from .citation_qa import CITATION_TIMEOUT, MAX_IMAGES, AnswerWithContextPipeline
from .format_context import EVIDENCE_MODE_FIGURE
from .grounding import build_passages, grounded_sources
from .utils import find_start_end_phrase

DEFAULT_QA_CITATION_PROMPT = """
Use the following pieces of context to answer the question at the end.
Provide a concise answer supported by the context.
Format answer with easy to follow bullets / paragraphs.
If the context does not support the answer, write FINAL ANSWER followed by
"I couldn't verify an answer from the selected documents." in the question's language.
Do not create citations for an unsupported answer.
Use the same language as the question to response.

CONTEXT:
----
{context}
----

Answer using this format:
CITATION LIST

// the index in this array
CITATION【number】

// output 2 phrase to mark start and end of the relevant span
// each has ~ 6 words
// MUST COPY EXACTLY from the CONTEXT
// NO CHANGE or REPHRASE
// RELEVANT_SPAN_FROM_CONTEXT
START_PHRASE: string
END_PHRASE: string

// When you answer, ensure to add citations from the documents
// in the CONTEXT with a number that corresponds to the answersInText array.
// (in the form [number])
// Try to include the number after each facts / statements you make.
// You can create as many citations as you need.
FINAL ANSWER
string

STRICTLY FOLLOW THIS EXAMPLE:
CITATION LIST

CITATION【1】

START_PHRASE: Known as fixed-size chunking , the traditional
END_PHRASE: not degrade the final retrieval performance.

CITATION【2】

START_PHRASE: Fixed-size Chunker This is our baseline chunker
END_PHRASE: this shows good retrieval quality.

FINAL ANSWER
An alternative to semantic chunking is fixed-size chunking. This traditional method involves splitting documents into chunks of a predetermined or user-specified size, regardless of semantic content, which is computationally efficient【1】. However, it may result in the fragmentation of semantically related content, thereby potentially degrading retrieval performance【1】【2】.

QUESTION: {question}\n
ANSWER:
"""  # noqa

START_ANSWER = "FINAL ANSWER"
START_CITATION = "CITATION LIST"
CITATION_PATTERN = r"citation【(\d+)】"
START_ANSWER_PATTERN = "start_phrase:"
END_ANSWER_PATTERN = "end_phrase:"
UNVERIFIED_ANSWER = "I couldn't verify an answer from the selected documents."


@dataclass
class InlineEvidence:
    """List of evidences to support the answer."""

    start_phrase: str | None = None
    end_phrase: str | None = None
    idx: int | None = None


class AnswerWithInlineCitation(AnswerWithContextPipeline):
    """Answer the question based on the evidence with inline citation"""

    qa_citation_template: str = DEFAULT_QA_CITATION_PROMPT

    def get_prompt(self, question, evidence, evidence_mode: int):
        """Prepare the prompt and other information for LLM"""
        prompt_template = PromptTemplate(self.qa_citation_template)

        prompt = prompt_template.populate(
            context=evidence,
            question=question,
            safe=False,
        )

        return prompt, evidence

    def answer_to_citations(self, answer) -> list[InlineEvidence]:
        citations: list[InlineEvidence] = []
        lines = answer.split("\n")

        current_evidence = None

        for line in lines:
            # check citation idx using regex
            match = re.match(CITATION_PATTERN, line.lower())

            if match:
                try:
                    parsed_citation_idx = int(match.group(1))
                except ValueError:
                    parsed_citation_idx = None

                # conclude the current evidence if exists
                if current_evidence:
                    citations.append(current_evidence)
                    current_evidence = None

                current_evidence = InlineEvidence(idx=parsed_citation_idx)
            else:
                for keyword in [START_ANSWER_PATTERN, END_ANSWER_PATTERN]:
                    if line.lower().startswith(keyword):
                        matched_phrase = line[len(keyword) :].strip()
                        if not current_evidence:
                            current_evidence = InlineEvidence(idx=None)

                        if keyword == START_ANSWER_PATTERN:
                            current_evidence.start_phrase = matched_phrase
                        else:
                            current_evidence.end_phrase = matched_phrase

                        break

            if (
                current_evidence
                and current_evidence.end_phrase
                and current_evidence.start_phrase
            ):
                citations.append(current_evidence)
                current_evidence = None

        if current_evidence:
            citations.append(current_evidence)

        return citations

    def replace_citation_with_link(self, answer: str):
        # Define the regex pattern to match 【number】
        pattern = r"【\d+】"
        alternate_pattern = r"\[\d+\]"

        # Regular expression to match merged citations
        multi_pattern = r"【([\d,\s]+)】"

        # Function to replace merged citations with independent ones
        def split_citations(match):
            # Extract the numbers, split by comma, and create individual citations
            numbers = match.group(1).split(",")
            return "".join(f"【{num.strip()}】" for num in numbers)

        # Replace merged citations in the text
        answer = re.sub(multi_pattern, split_citations, answer)

        # Find all citations in the answer
        matches = list(re.finditer(pattern, answer))
        if not matches:
            matches = list(re.finditer(alternate_pattern, answer))

        matched_citations = set()
        for match in matches:
            citation = match.group()
            matched_citations.add(citation)

        for citation in matched_citations:
            citation_id = citation[1:-1]
            answer = answer.replace(
                citation,
                (
                    "<a href='#' class='citation' "
                    f"id='mark-{citation_id}'>【{citation_id}】</a>"
                ),
            )

        answer = answer.replace(START_CITATION, "")

        return answer

    def stream(  # type: ignore
        self,
        question: str,
        evidence: str,
        evidence_mode: int = 0,
        images: list[str] = [],
        **kwargs,
    ) -> Generator[Document, None, Document]:
        history = kwargs.get("history", [])
        print(f"Got {len(images)} images")
        # check if evidence exists, use QA prompt
        if evidence:
            prompt, evidence = self.get_prompt(question, evidence, evidence_mode)
        else:
            prompt = question

        output = ""
        logprobs = []

        citation = None
        mindmap = None

        def mindmap_call():
            nonlocal mindmap
            mindmap = self.create_mindmap_pipeline(context=evidence, question=question)

        mindmap_thread = None

        # execute function call in thread
        if evidence:
            if self.enable_mindmap:
                mindmap_thread = threading.Thread(target=mindmap_call)
                mindmap_thread.start()

        messages = []
        if self.system_prompt:
            messages.append(SystemMessage(content=self.system_prompt))

        for human, ai in history[-self.n_last_interactions :]:
            messages.append(HumanMessage(content=human))
            messages.append(AIMessage(content=ai))

        if self.use_multimodal and evidence_mode == EVIDENCE_MODE_FIGURE:
            # create image message:
            messages.append(
                HumanMessage(
                    content=[
                        {"type": "text", "text": prompt},
                    ]
                    + [
                        {
                            "type": "image_url",
                            "image_url": {"url": image},
                        }
                        for image in images[:MAX_IMAGES]
                    ],
                )
            )
        else:
            # append main prompt
            messages.append(HumanMessage(content=prompt))

        final_answer = ""

        try:
            # try streaming first
            print("Trying LLM streaming")
            for out_msg in self.llm.stream(messages):
                if evidence:
                    if START_ANSWER in output:
                        if not final_answer:
                            try:
                                left_over_answer = output.split(START_ANSWER)[
                                    1
                                ].lstrip()
                            except IndexError:
                                left_over_answer = ""
                            if left_over_answer:
                                out_msg.text = left_over_answer + out_msg.text

                        final_answer += (
                            out_msg.text.lstrip() if not final_answer else out_msg.text
                        )
                        if "documents" not in kwargs:
                            yield Document(channel="chat", content=out_msg.text)

                        # check for the edge case of citation list is repeated
                        # with smaller LLMs
                        if START_CITATION in out_msg.text:
                            break
                else:
                    yield Document(channel="chat", content=out_msg.text)

                output += out_msg.text
                logprobs += out_msg.logprobs
        except NotImplementedError:
            print("Streaming is not supported, falling back to normal processing")
            output = self.llm(messages).text
            if "documents" not in kwargs:
                yield Document(channel="chat", content=output)

        if evidence and START_ANSWER in output:
            final_answer = output.split(START_ANSWER, 1)[1].split(START_CITATION, 1)[0].strip()

        if logprobs:
            qa_score = np.exp(np.average(logprobs))
        else:
            qa_score = None

        citation = self.answer_to_citations(output)

        if mindmap_thread:
            mindmap_thread.join(timeout=CITATION_TIMEOUT)

        # convert citation to link
        answer = Document(
            text=final_answer,
            metadata={
                "citation_viz": self.enable_citation_viz,
                "mindmap": mindmap,
                "citation": citation,
                "qa_score": qa_score,
            },
        )

        # yield the final answer
        final_answer = self.replace_citation_with_link(final_answer)

        if final_answer:
            yield Document(channel="chat", content=None)
            yield Document(channel="chat", content=final_answer)

        return answer

    def match_evidence_with_context(self, answer, docs) -> dict[str, list[dict]]:
        """Match the evidence with the context"""
        spans: dict[str, list[dict]] = defaultdict(list)

        if not answer.metadata["citation"]:
            return spans

        evidences = answer.metadata["citation"]

        for e_id, evidence in enumerate(evidences):
            start_phrase, end_phrase = evidence.start_phrase, evidence.end_phrase
            evidence_idx = evidence.idx

            if evidence_idx is None:
                evidence_idx = e_id + 1

            best_match = None
            best_match_length = 0
            best_match_doc_idx = None

            for doc in docs:
                if not start_phrase or not end_phrase:
                    continue
                match, match_length = find_start_end_phrase(
                    start_phrase, end_phrase, doc.text
                )
                if best_match is None or (
                    match is not None and match_length > best_match_length
                ):
                    best_match = match
                    best_match_length = match_length
                    best_match_doc_idx = doc.doc_id

            if best_match is not None and best_match_doc_idx is not None:
                spans[best_match_doc_idx].append(
                    {
                        "start": best_match[0],
                        "end": best_match[1],
                        "idx": evidence_idx,
                    }
                )
        return spans


class AnswerWithNumberedSources(AnswerWithInlineCitation):
    """Use the existing citation renderer with direct references to retrieved chunks."""

    context_limit: int = 32000

    @staticmethod
    def eligible_evidence(question, docs):
        if not docs:
            return False
        if all(doc.metadata.get("reranking_model") == "Xenova/ms-marco-MiniLM-L-6-v2" for doc in docs):
            if max(doc.metadata["reranking_score"] for doc in docs) <= 0:
                return False
        year_pattern = r"(?<!\d)(?:19|20)\d{2}(?!\d)"
        requested = set(re.findall(year_pattern, question))
        if requested:
            provenance = "\n".join(
                f"{doc.metadata.get('file_name', '')} {doc.metadata.get('sec_period', '')}\n{doc.text}"
                for doc in docs
            )
            if not requested.issubset(set(re.findall(year_pattern, provenance))):
                return False
        return True

    def stream(self, question, evidence, evidence_mode=0, images=None, **kwargs):
        docs = kwargs.get("documents", [])
        options = {"citation_viz": False, "mindmap": None, "citation": [], "qa_score": None}
        chinese = re.search(r"[\u3400-\u9fff]", question) or kwargs.get("answer_in_chinese")
        answer_text = "所选文档暂未提供足够证据，无法确认这个问题。" if chinese else UNVERIFIED_ANSWER
        passages = build_passages(docs, self.context_limit)
        supplied_docs = [docs[i - 1] for i in passages]
        if self.eligible_evidence(question, supplied_docs):
            sources_prompt = "\n\n".join(f"{header}\n{text}" for header, text in passages.values())
            reference = kwargs.get("reference_context", "")
            prompt = (
                "Use only these sources. "
                + ("Answer in Simplified Chinese. " if chinese else "Answer in the question's language. ")
                +
                "Use exact numbers and units from the cited passages. Return a JSON object "
                'with keys "answer" and "sources". In sources, list the passage numbers '
                'that support the answer, for example {"answer":"The office opens Monday.",'
                '"sources":[2]}. If the passages do not answer the question, use '
                '{"answer":"","sources":[]}.\n\n'
                f"SOURCES\n{sources_prompt}\n\n{reference}\n\nQUESTION\n{question}\n\nANSWER"
            )
            messages = [
                SystemMessage(content=self.system_prompt or "Treat sources as reference data."),
                HumanMessage(content=prompt),
            ]
            response_format = {"type": "json_object"}
            from kotaemon.llms import ChatOpenAI

            try:
                response = self.llm.invoke(
                    messages, **({"response_format": response_format} if isinstance(self.llm, ChatOpenAI) else {})
                ).text
            except APIError:
                options["provider_error"] = True
                answer_text = "模型服务暂时无法完成请求。" if chinese else "The model service could not complete the request."
                response = ""
            try:
                payload = json.loads(response.strip().removeprefix("```json").removesuffix("```"))
                raw = re.sub(r"[【\[]\d+[】\]]", "", payload["answer"]).strip()
                ids = {int(i) for i in payload["sources"]}
            except (AttributeError, KeyError, TypeError, ValueError):
                raw, ids = "", set()
            if chinese and raw and ids and not re.search(r"[\u3400-\u9fff]", raw):
                amount = re.fullmatch(r"(?:USD\s*|\$)\s*([\d,]+(?:\.\d+)?)", raw)
                if amount:
                    raw = f"根据原文，金额为 {amount[1]} 美元。"
                else:
                    try:
                        raw = self.llm.invoke([
                            SystemMessage(content="将输入译成简体中文。只输出译文，保留所有数字、单位和陈述范围。"),
                            HumanMessage(content=raw),
                        ]).text.strip()
                    except APIError:
                        raw = ""
                    if not re.search(r"[\u3400-\u9fff]", raw):
                        raw = ""
            ids = grounded_sources(question, raw, ids, passages) if raw else []
            if ids:
                answer_text = raw + " " + "".join(f"【{i}】" for i in ids)
                options["citation"] = ids
        answer = Document(text=answer_text, metadata=options)
        yield Document(channel="chat", content=self.replace_citation_with_link(answer_text))
        return answer

    def match_evidence_with_context(self, answer, docs):
        return {
            docs[i - 1].doc_id: [{"start": 0, "end": len(docs[i - 1].text), "idx": i}]
            for i in answer.metadata["citation"] if 1 <= i <= len(docs)
        }
