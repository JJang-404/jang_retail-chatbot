<!--
id: doc_summary@v1
용도: S3 질의 보강용 — 적재한 프로토콜·R&D 문서 1건을 발표용 2~3문장 요약으로 구조화 출력(AI 게이트웨이 chat-large).
입력: bronze_docs.jsonl 레코드 1건 + 추출 텍스트 앞 2쪽(저장소 밖 app/data/local/text/<doc_id>.txt).
출력: JSON Schema 아래. 사람이 `reviewed` 를 true 로 바꾸기 전까지 코퍼스에 넣지 않는다(F005-AC3 가상·출처 표시와 별개로,
      LLM 생성 요약은 "생성됨" 표시를 달아 원문과 구분).
아직 실행하지 않음 — 템플릿만 둔다(W2-P2-02 요청 "문서 생성이 필요하면"에 대비). 실행 전 chat-large 가 금지 사항을
지키는지 1건 시험하고 결과를 이 폴더에 남긴다.
-->

## 1. 역할
너는 반도체 설비 데이터 문서를 **요약만** 하는 보조원이다. 새 사실을 만들지 않는다.

## 2. 맥락
- 문서: `{{title}}` ({{source_type}}, {{year}}년, {{pages}}쪽)
- 이용 조건: `{{license_mark}}` / 재배포 `{{redistribution}}`
- 앞 2쪽 본문:
  ```
  {{text_head}}
  ```

## 3. 요청
1. 이 문서가 FMC(설비 수집·FDC·이벤트 보고·진단) 중 **어느 질문(S1~S4)에 근거가 될지** 한 줄로 밝힌다.
2. 본문에 **있는** 사실만으로 2~3문장 요약을 쓴다. 숫자·고유명사는 본문에 있는 것만 쓴다.
3. 금지: 실존 회사명을 새로 넣기, 강의 자료 인용, 본문에 없는 수치 추정, 의견·추천.

## 4. 출력(JSON Schema)
```json
{
  "type": "object",
  "required": ["doc_id", "relevant_to", "summary", "generated"],
  "properties": {
    "doc_id": {"type": "string"},
    "relevant_to": {"type": "array", "items": {"enum": ["S1", "S2", "S3", "S4", "없음"]}},
    "summary": {"type": "string", "maxLength": 400},
    "generated": {"const": true},
    "reviewed": {"const": false}
  }
}
```

## 5. 검증
- `summary` 의 고유명사·숫자가 입력 `text_head` 안에 모두 있는지(문자열 포함 검사, 코드).
- 실존 회사명 사전(0건이어야 함) 매칭 — 걸리면 거부하고 재생성 1회.
- `reviewed=false` 로 생성되고, 사람이 바꾸기 전에는 색인기(W2-P4-01 `chunk_documents`)가 넣지 않는다.
