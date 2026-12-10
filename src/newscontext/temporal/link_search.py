"""문장 분할·명시적 정책명 검색·원문 날짜 구간 선택. I/O·모델 판단 없음."""
import re

from newscontext.temporal.link_contracts import TextSpan


ACTION = r"(?:시행|발효|도입)(?!\s*(?:령|규정|규칙|방안|방침|일|시점|계획))"
DATE = r"(?:\d{4}년\s*)?(?:\d{1,2}월\s*)?\d{1,2}일|(?:\d{4}년\s*)?\d{1,2}월"


def sentence_spans(text: str) -> tuple[TextSpan, ...]:
    """문단을 문장으로 나누되 소수점·원문 위치를 보존한다.

    입력: text 저장 원문 구간. 출력: 문장별 TextSpan 튜플. 언어 전반의 완전한 문장 분석기는 아니다."""
    return tuple(TextSpan(start=m.start(), end=m.end(), text=m.group())
                 for m in re.finditer(r".+?(?:[.!?。](?=\s|$)|$)", text, re.S) if m.group().strip())


def has_policy(text: str, policy_quote: str) -> bool:
    """구체적 정책명이 명시적으로 나타나는지 확인한다.

    입력: text 문장, policy_quote 정책명. 출력: bool. 공백 차이만 허용하며 별칭·유사도 병합은 없다."""
    words = policy_quote.split()
    if not words or len("".join(words)) < 6:
        return False
    normalized = "".join(words)
    pattern = (r"(?<![0-9A-Za-z가-힣])" + r"\s*".join(re.escape(char) for char in normalized)
               + r"(?![0-9A-Za-z])")
    return re.search(pattern, text) is not None


def previous_pairs(text: str, policy_quote: str) -> list[tuple[TextSpan, TextSpan]]:
    """앞 문장의 날짜를 참조할 수 있는 같은 정책의 문장 쌍을 찾는다.

    입력: text 원문, policy_quote 정책명. 출력: (바로 앞 문장, 날짜 없는 시행 문장) 목록.
    다른 문장·기사로 건너뛰거나 대명사만으로 동일 정책을 추정하지 않는다."""
    sentences = sentence_spans(text)
    result = []
    for index, target in enumerate(sentences):
        if index and has_policy(target.text, policy_quote) and re.search(ACTION, target.text):
            if not re.search(DATE, target.text):
                reference = sentences[index-1]
                if has_policy(reference.text, policy_quote):
                    result.append((reference, target))
    return result


def date_spans(sentence: TextSpan) -> tuple[TextSpan, ...]:
    """문장의 명시적 날짜 표현을 원문 구간 위치로 반환한다.

    입력: sentence 문장 구간. 출력: 날짜 TextSpan 튜플. 생략된 연·월·일은 채우지 않는다."""
    return tuple(TextSpan(start=sentence.start+m.start(), end=sentence.start+m.end(), text=m.group())
                 for m in re.finditer(DATE, sentence.text))
