<div align="center">

# TTimer

**빨간 면적이 줄어드는 모습으로 남은 시간을 확인하는 Windows용 60분 타이머**

<img src="assets/preview.png" alt="45분으로 설정하고 시작 대기 중" width="29%"> &nbsp;
<img src="assets/focus.png" alt="25분 남은 타이머" width="29%"> &nbsp;
<img src="assets/last-five.png" alt="5분 남은 타이머" width="29%">

[설치와 실행](#설치와-실행) · [다이얼 조작](#다이얼-조작) · [소리 설정](#소리-설정)

</div>

## 설치와 실행

### Python 없이 실행하기

[Releases](https://github.com/potatorious/TTimer/releases/latest)에서 **TTimer-portable.zip**을 받아 원하는 곳에 압축을 풀고, 풀린 **TTimer** 폴더의 **TTimer.exe**를 실행하세요. Python을 따로 설치할 필요가 없습니다. 함께 있는 DLL 파일과 **runtime** 폴더는 실행에 필요하니 지우거나 옮기지 마세요.

TTimer.exe는 Python 공식 배포판에 들어 있는 서명된 실행 파일이라 Smart App Control이 켜져 있어도 실행됩니다. 파일 탐색기에서는 Python 아이콘으로 보이지만, 실행하면 창과 작업표시줄에는 TTimer 아이콘이 표시됩니다. 이 버전에서 사용자 음원은 WAV 파일만 쓸 수 있습니다.

### Python으로 실행하기

Windows에서 Tkinter가 포함된 **Python 3.12 이상**을 사용합니다. [소스 ZIP](https://github.com/potatorious/TTimer/archive/refs/heads/main.zip)을 받아 압축을 풀거나 Git으로 복제하세요.

```powershell
git clone https://github.com/potatorious/TTimer.git
cd TTimer
```

프로젝트 폴더에서 아래 명령으로 Pillow를 설치하고 타이머를 실행합니다.

```powershell
python -m pip install -r requirements.txt
python TTimer.pyw
```

다음부터는 **TTimer.pyw**를 더블클릭해도 됩니다.

## 다이얼 조작

처음 열면 45분으로 맞춰져 있습니다. 검정 손잡이를 돌려 시간을 정하고 **▶**를 누르세요. 손을 떼면 설정한 시간에서 대기합니다.

| 하고 싶은 일 | 조작 |
| --- | --- |
| 시간 맞추기 | 손잡이 끝이 그리는 원 안에서 클릭하거나 드래그합니다. 1분 단위로 바뀌며, 드래그를 시작하면 원 밖까지 움직여도 됩니다. |
| 60분 맞추기 | 12시 방향의 0에서 반시계 방향으로 한 바퀴 돌립니다. |
| 시작 · 일시정지 | 가운데 버튼을 누르거나 <kbd>Space</kbd>를 누릅니다. |
| 0분으로 초기화 | <kbd>R</kbd>을 누릅니다. |
| 창 옮기기 | 손잡이 반경 바깥의 빨간 면, 여백, 숫자나 테두리를 끕니다. |
| 크기 · 항상 위에 표시 | 우클릭 메뉴에서 설정합니다. 한 변의 길이는 200, 250, 300, 400px 중에서 선택합니다. |
| 종료 | <kbd>Esc</kbd>를 누르거나 우클릭 메뉴에서 **종료**를 선택합니다. 메뉴나 소리 설정 창이 열려 있을 때는 <kbd>Esc</kbd>가 그 창만 닫습니다. |

## 소리 설정

**우클릭 → 소리 설정**에서 알림을 개별적으로 켜고, 음량을 0~200%로 조절하거나 원하는 음원으로 바꿀 수 있습니다. ▶로 미리 듣고 **저장**을 누르세요.

| 알림 | 기본음 | 울리는 시점 |
| --- | --- | --- |
| 매초 | 작은 초침 소리 | 분이 바뀌는 순간을 제외한 매초 |
| 매분 | 다이얼의 작은 클릭음 | 남은 시간이 정확히 분 단위가 될 때 |
| 5분 | 다이얼의 큰 클릭음 | 5분, 10분, 15분처럼 5분 단위가 될 때 매분 알림 대신 재생 |
| 종료 | 두 음으로 이어지는 차임 | 남은 시간이 0이 될 때 |

처음에는 네 알림 모두 꺼져 있습니다. 다이얼을 돌리거나 가운데 버튼을 누를 때 나는 조작음은 알림 설정과 관계없이 들립니다.

<details>
<summary>사용자 음원과 설정 저장 위치</summary>

44.1kHz 모노 16비트 PCM WAV 파일은 바로 사용할 수 있습니다. MP3, WMA 등 다른 형식은 같은 Python 환경에 PyAV를 설치하세요.

```powershell
python -m pip install av
```

창 위치와 크기, 항상 위 표시, 알림 설정은 `%LOCALAPPDATA%\TTimer`에 저장됩니다.

</details>

<details>
<summary>Python 없이 실행되는 ZIP 만들기</summary>

Python 공식 임베디드 패키지, Tkinter, Pillow, TTimer 소스를 묶어 `dist\TTimer-portable.zip`을 만듭니다. 같은 버전(기본값 3.12.10)의 64비트 Python이 설치되어 있어야 하며, 처음 실행할 때 인터넷 연결이 필요합니다.

```powershell
powershell -ExecutionPolicy Bypass -File tools\build-portable.ps1
```

스크립트는 받은 패키지의 SHA-256과 서명을 확인합니다. Python 버전을 바꿀 때는 `-PythonVersion`과 `-EmbedSha256`을 함께 지정하세요. Pillow는 출시된 지 시간이 좀 지난 버전을 쓰는 편이 안전합니다. 서명이 없는 Pillow 파일은 Smart App Control이 평판으로 판단하는데, 갓 나온 버전은 평판이 아직 쌓이지 않았을 수 있습니다.

</details>

Mira was here ☕
