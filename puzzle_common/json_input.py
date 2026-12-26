"""Consistent JSON decoding failures at both puzzle input boundaries."""

import json


def decode_json(text: str, error_type: type[Exception], source: str = "JSON") -> object:
    if not isinstance(text, str):
        raise TypeError(f"{source} 입력은 문자열이어야 합니다.")
    try:
        return json.loads(text)
    except json.JSONDecodeError as error:
        hint = {
            "Expecting property name enclosed in double quotes": "항목 이름을 큰따옴표로 감싸 주세요.",
            "Expecting value": "값이 빠졌거나 JSON 이외의 문자가 있어요.",
            "Expecting ',' delimiter": "값 사이의 쉼표와 닫는 괄호를 확인하세요.",
            "Extra data": "퍼즐 앞뒤의 설명을 빼고 JSON 하나만 넣어 주세요.",
        }.get(error.msg, "괄호와 따옴표가 짝을 이루는지 확인하세요.")
        raise error_type(
            f"{source} 형식 오류 (줄 {error.lineno}, 열 {error.colno}) · {hint}"
        ) from error
    except (RecursionError, ValueError) as error:
        raise error_type(
            f"{source}이 너무 복잡하거나 지원하지 않는 값이 있습니다."
        ) from error
