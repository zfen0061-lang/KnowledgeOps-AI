"""Prepare bilingual search queries without changing the user's question."""

import re
from collections import Counter

from openai import APIError

from kotaemon.base import HumanMessage, SystemMessage
from ktem.index.file.filing_scope import DATE_MONTH, DATE_NUMERIC, mentioned_dates


QUERY_NUMBER = re.compile(r"\d+(?:,\d{3})*(?:\.\d+)?")


def _query_numbers(query):
    """Compare dates by calendar value and preserve other numeric terms."""
    def remove_valid_date(match):
        return " " if mentioned_dates(match[0]) else match[0]

    numbers_only = DATE_NUMERIC.sub(remove_valid_date, query)
    numbers_only = DATE_MONTH.sub(remove_valid_date, numbers_only)
    amounts = Counter(value.replace(",", "") for value in QUERY_NUMBER.findall(numbers_only))
    return mentioned_dates(query), amounts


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
    if _query_numbers(question) != _query_numbers(translated):
        return question
    return translated
