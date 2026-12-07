# spec-ratchet

Claude Code 용 스펙 주도 개발 플러그인 `spec`. [cc-sdd](https://github.com/gotalab/cc-sdd) v3.1.0 의 `kiro-*` 스킬을 고쳐 묶었다.

> 아직 만드는 중이다. 진행 상황과 설계는 [PLAN.md](PLAN.md) 에 있다.

## 설치

```
/plugin marketplace add Vios276/spec-ratchet
/plugin install spec@spec-ratchet
```

## 쓰는 법

스킬은 `/spec:이름` 으로 부른다. 목록과 흐름은 스킬이 들어온 뒤 적는다.

## 개발

```bash
claude --plugin-dir .   # 저장소 루트에서, 설치 없이 붙여 띄우기
# 고친 뒤 세션 안에서: /reload-plugins
```

## 라이선스

MIT. 원저작물(cc-sdd · superpowers)의 고지는 [NOTICE](NOTICE) 에 있다.
