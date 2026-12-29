# Minamo 확장 스토어

Minamo 앱에서 쓰는 확장 저장소입니다. 앱의 확장 스토어 설정에 아래 주소를 추가하세요. 만화와 애니는 따로 등록합니다.

| 종류 | 주소 |
|---|---|
| 만화 | `https://raw.githubusercontent.com/Arihany/Minamo_extension/main/manga/index.json` |
| 애니 | `https://raw.githubusercontent.com/Arihany/Minamo_extension/main/anime/index.json` |

## 업데이트 올리기

1. 확장의 `build.gradle.kts`에서 `versionCode`를 1 올립니다.
2. `python publish.py`를 실행합니다. 확장을 빌드해 `apk`, `icon`, 목록 파일을 갱신합니다.
3. 커밋하고 푸시합니다.

내용이 바뀌었는데 버전을 올리지 않았거나 서명 키가 다르면 스크립트가 아무것도 바꾸지 않고 멈춥니다.
`apk`, `icon`, `manga`, `anime` 폴더는 스크립트가 만드므로 직접 고치지 않습니다.
