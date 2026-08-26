# StructVerify 시연 자료 (녹화용 킷)

이 폴더 하나만 있으면 영상 녹화가 됩니다. **`대본.md`를 보면서** 순서대로 진행하세요.

## 📁 폴더 구성
```
시연자료/
├── README.md            ← (이 파일) 준비·실행 안내
├── 대본.md              ← 장면별 멘트 + 코드 + 예상 결과  ★ 이걸 보고 녹화
├── config.yaml           ← 라이브러리 전체 설정(참조용)
├── data/
│   ├── 제품안전기준.pdf   ← 규정집 (검증 기준)
│   └── 시험성적서.txt     ← 검증 대상 (어려운 케이스)
├── 01_기본_사용법.py     ← 씬3: 규정집 올리고 검사하고 결과 읽기
├── 02_설정_config.py     ← 씬4: 설정값의 의미
├── 03_로그_설정.py       ← 씬5: 로그를 파일로 저장
└── 04_에이전트_모드.py    ← 씬6: 큰 규정집 → 에이전트가 스스로 조항 탐색
```

## ✅ 녹화 전 준비 (1회)

1. **파이썬 3.10+** 설치 확인
2. **라이브러리 설치**:
   ```bash
   pip install structverify
   ```
   > (아직 PyPI 배포 전이면 팀 위키의 wheel 파일로:
   > `pip install structverify-0.3.0-py3-none-any.whl`)
3. **API 키 등록** — 터미널에 미리 (화면에 노출 안 되게):
   ```bash
   export UPSTAGE_API_KEY="up_..."      # (팀 채널에서 키 확인)
   ```
4. VS Code에서 **이 `시연자료` 폴더를 열기** (File → Open Folder)
5. 글꼴 크게 (Cmd += 두세 번), 밝은 테마 권장

## ▶️ 실행 순서

VS Code 통합 터미널에서 (반드시 이 폴더 안에서):
```bash
python 01_기본_사용법.py
python 02_설정_config.py
python 03_로그_설정.py       # 실행 후 verification.log 열어 보여주기
python 04_에이전트_모드.py
```

각 스크립트는 **주석이 자세히 달려 있어** 편집기에서 열어 코드를 보여주며 설명하면 됩니다.

## 💡 녹화 팁
- 각 `.py` 파일을 **먼저 편집기에서 열어 코드를 보여주고** → 터미널에서 실행 → 결과 설명
- `03` 실행 후엔 생성된 **`verification.log`** 파일을 VS Code에서 열어 보여주세요
- 첫 실행은 임베딩·LLM 호출로 몇 초 걸립니다 (편집으로 컷하거나 그대로 둬도 OK)
- 멘트·예상 결과는 전부 **`대본.md`**에 있습니다

## ❓ 문제가 생기면
- `ModuleNotFoundError: structverify` → `pip install structverify` 다시
- `... provider ... 키` 관련 에러 → `export UPSTAGE_API_KEY=...` 했는지 확인
- 파일을 못 찾는다는 에러 → 터미널이 **`시연자료` 폴더 안**인지 확인 (`pwd`)
