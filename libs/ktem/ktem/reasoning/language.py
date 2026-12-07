"""Prepare bilingual search queries without changing the user's question."""

import re

from openai import APIError

from kotaemon.base import HumanMessage, SystemMessage


def search_query(question, llm):
    if not re.search(r"[\u3400-\u9fff]", question):
        return question
    try:
        translated = llm.invoke(
            [
                SystemMessage(
                    content="Translate the search query to English. Return only the translation. Preserve names, dates and amounts."
                ),
                HumanMessage(content=question),
            ]
        ).text.strip()
    except APIError:
        return question
    if not translated or re.search(r"[\u3400-\u9fff]", translated):
        return question
    return translated
