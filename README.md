# spec-ratchet

Claude Code 용 스펙 주도 개발 플러그인 `spec`. 요구사항 → 설계 → 태스크 → 구현 → 검증을 스킬로 나눠 진행한다.

[cc-sdd](https://github.com/gotalab/cc-sdd) v3.1.0 의 `kiro-*` 스킬 17개를 Claude Code 전용으로 고쳐 묶고, 회고 스킬 하나를 더했다. 독립 검토는 유지하면서 같은 테스트의 반복 실행과 메인 세션의 컨텍스트 사용량을 줄이는 것이 목표다.

## 설치

```
/plugin marketplace add Vios276/spec-ratchet
/plugin install spec@spec-ratchet
```

특정 버전에 고정하려면 `/plugin marketplace add Vios276/spec-ratchet#v0.1.0` 처럼 태그를 붙인다.

## 흐름

스킬은 `/spec:이름` 으로 부른다.

```
새 작업      /spec:discovery "<하려는 일>"        어느 경로로 갈지 정한다
작은 기능    /spec:quick "<설명>" [--auto]         요구사항 · 설계 · 태스크를 한 번에
단계별       /spec:init → /spec:requirements → /spec:design → /spec:tasks
여러 스펙    /spec:batch                           로드맵의 스펙을 의존 순서대로 생성
구현         /spec:impl <기능>                     태스크마다 구현 → 독립 검토 → 커밋
검증         /spec:validate-impl <기능>            전체 테스트와 기능 단위 통합 확인
회고         /spec:retro <기능>                    수치와 스킬 수정안 초안
```

`/spec:impl` 은 끝에 `/spec:validate-impl` 을 스스로 돌린다. 스펙 하나가 끝나면 다음 스펙은 새 세션에서 시작한다.

## 스킬

| 스킬 | 인자 | 하는 일 |
|---|---|---|
| `spec:discovery` | `<하려는 일>` | 기존 스펙 확장 · 스펙 불필요 · 새 스펙 · 여러 스펙 중 어느 경로인지 정하고 brief 를 쓴다 |
| `spec:init` | `<설명>` | 스펙 폴더와 `spec.json` 을 만든다 |
| `spec:requirements` | `<기능>` | EARS 형식 요구사항을 쓴다 |
| `spec:design` | `<기능> [-y]` | 설계 문서를 쓴다. 사람이 정할 결정이 남았거나 1,000줄을 넘으면 승인을 보류한다 |
| `spec:tasks` | `<기능> [-y] [--sequential]` | 구현 태스크를 만든다. 설계가 보류 중이면 `-y` 로도 진행하지 않는다 |
| `spec:quick` | `<설명> [--auto]` | 위 네 단계를 이어서 돌린다. 작은 기능의 기본 경로 |
| `spec:batch` | | 로드맵의 스펙들을 의존 순서대로 병렬 생성한다 |
| `spec:status` | `<기능>` | 단계 · 태스크 진행 · 구현 기록을 보여 준다 |
| `spec:impl` | `<기능> [태스크 번호] [--review required\|inline\|off]` | 태스크를 TDD 로 구현하고 검토받아 커밋한다 |
| `spec:review` | `<태스크>` | 태스크 하나를 스펙과 실제 변경에 대조해 검토한다 |
| `spec:debug` | `<실패 요약>` | 막힌 태스크의 근본 원인을 조사한다 |
| `spec:verify-completion` | `<종류> <주장>` | 완료 주장을 증거와 대조한다 |
| `spec:validate-gap` | `<기능>` | 기존 코드와 요구사항의 차이를 분석한다(기존 코드에 얹는 작업용) |
| `spec:validate-design` | `<기능>` | 설계를 검토하고, 사람이 정할 결정을 확정해 보류를 푼다 |
| `spec:validate-impl` | `<기능>` | 전체 테스트를 실행하고 기능 단위로 GO / NO-GO 를 낸다 |
| `spec:steering` | | 프로젝트 스티어링 문서(product · tech · structure)를 만든다 |
| `spec:steering-custom` | | 주제별 규칙을 만든다. 파일 경로에 묶이는 주제는 `.claude/rules/` 경로 규칙으로 낸다 |
| `spec:retro` | `<기능>` | 끝난 스펙의 수치를 재고 스킬 수정안을 PR 본문 초안으로 쓴다 |

`spec:discovery` · `spec:impl` · `spec:retro` 는 직접 불러야만 실행된다.

## 프로젝트에 생기는 것

```
specs/
├── <기능>/
│   ├── spec.json          단계와 승인 상태, 설계 보류 사유
│   ├── requirements.md
│   ├── design.md
│   ├── tasks.md           체크박스와 태스크 표시만
│   ├── progress.md        구현 기록(덧붙이기 전용): 시작 · 수정 왕복 · 미룬 지적 · 결정 · 막힘 · 완료 · 검증
│   └── _impl/             구현 보고와 회고 초안. gitignore 한다
├── _steering/             product · tech · structure · roadmap
├── _templates/            플러그인의 문서 틀을 프로젝트에서 바꿔 쓰고 싶을 때(같은 상대 경로의 파일이 우선한다)
└── _archive/              끝난 스펙. 지우지 않고 git mv 로 옮긴다
```

밑줄로 시작하는 폴더는 기능 스펙이 아니다. `.gitignore` 에 `specs/*/_impl/` 을 넣어 둔다.

## cc-sdd 와 다른 점

- **이름과 폴더**: `/kiro-spec-design` → `/spec:design`, `.kiro/specs/` → `specs/`, `.kiro/steering/` → `specs/_steering/`.
- **진행 기록**: 구현 메모를 tasks.md 에 쌓지 않고 `progress.md` 에 한 줄씩 적는다. 메인 세션은 tasks.md 전체를 읽지 않는다.
- **보고는 파일로**: 구현자는 상세 보고를 파일에 쓰고 짧은 상태 블록만 돌려준다. 리뷰어는 그 파일과 실제 변경을 직접 읽는다.
- **코드 상태 비교**: 작업 트리 전체의 트리 해시를 테스트 증거 · 리뷰 판정 · 완료 직전에 남기고, 셋이 같으면 테스트를 다시 돌리지 않는다. 다르면 완료를 보류한다.
- **범위 좁힌 재검토**: 반려 뒤에는 전체 검토를 다시 하지 않고, 이전 지적의 해결 여부와 실제 수정분만 본다.
- **사용자 변경 보존**: 미리 있던 변경은 커밋에 넣지 않는다. 실행 중 생긴 변경이라도 구현자 · 리뷰어가 만든 것이 아니면 지우지 않고 멈춰서 묻는다.
- **결정**: 스펙이 답하지 않는 결정은 권장안으로 진행하고 기록한다. 되돌릴 수 없는 경계(삭제 · 결제 · 외부 발송, 또는 프로젝트가 정한 목록)에 닿을 때만 멈춘다.
- **설계 보류**: 설계 문서에 「Decisions for Humans」 절이 필수다. 사람이 정할 결정이 남았거나 1,000줄을 넘으면 승인과 태스크 생성을 막는다.
- **에이전트 정의**: 구현자 · 리뷰어 · 재검토자 · 디버거를 플러그인 에이전트로 두고, 서브에이전트가 다시 서브에이전트를 띄우지 못하게 한다.
- **압축 훅**: 압축 전후에 진행 중인 스킬 · 스펙 경로 · 단계를 잇도록 알린다.
- Codex · Cursor 등 다른 도구용 분기는 걷어냈다.

## 측정

`scripts/measure.py` 는 Claude Code 세션 기록에서 서브에이전트 수, 검토 판정과 반려율, 테스트 실행 횟수, 완료 태스크당 토큰을 집계한다. 표준 라이브러리만 쓴다.

```bash
python3 scripts/measure.py ~/.claude/projects/<프로젝트 폴더> --spec <기능>
```

`/spec:retro` 가 이 스크립트를 쓴다. 테스트 실행은 vitest · jest · playwright 와 `npm test` 계열만 인식한다.

## 개발

```bash
claude --plugin-dir .       # 저장소 루트에서, 설치 없이 붙여 띄우기
claude plugin validate .    # 매니페스트 · 스킬 · 에이전트 · 훅 검사
# 고친 뒤 세션 안에서: /reload-plugins
```

스킬을 고치면 `.claude-plugin/plugin.json` 의 `version` 을 올린다. 올리지 않으면 설치본이 갱신되지 않는다.

## 라이선스

MIT. 원저작물(cc-sdd · superpowers)의 고지는 [NOTICE](NOTICE) 에 있다.
