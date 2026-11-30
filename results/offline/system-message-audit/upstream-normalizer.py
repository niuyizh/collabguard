def _normalize_request_messages(messages: list[dict], *, keep_reasoning_content: bool=True) -> list[dict]:
    """Make message payloads acceptable to stricter OpenAI-compatible gateways.

    ``keep_reasoning_content`` selects provider-native thinking continuation
    fields. Strict endpoints receive only their supported message fields.
    """
    dropped = frozenset() if keep_reasoning_content else frozenset({'reasoning_content'})
    allowed = _REQUEST_MESSAGE_FIELDS - dropped
    normalized: list[dict] = []
    for message in messages:
        item = {key: value for key, value in message.items() if key in allowed}
        if item.get('content') is None:
            item['content'] = ''
        if item.get('role') == 'assistant' and item.get('tool_calls') and (item.get('content') == ''):
            item['content'] = ' '
        normalized.append(item)
    return normalized
