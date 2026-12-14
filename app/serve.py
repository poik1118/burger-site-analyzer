"""리버스 프록시 뒤 실행기:  python serve.py   (= 0.0.0.0:6000, 다른 포트는 python serve.py 8000)

왜 필요한가: 일부 리버스 프록시는 경로의 %인코딩을 풀어서 넘긴다.
그래서 '…/경기도 화성시 효행로 269'처럼 링크 뒤에 한글·공백 주소를 붙이면 요청 줄이 깨져
uvicorn이 앱에 닿기도 전에 'Invalid HTTP request received.'(400)로 막는다. (?q= 방식은 영향 없음)
여기서는 uvicorn이 읽기 직전에 요청 줄의 경로를 다시 %인코딩한다. 앱 코드(main.py)는 그대로다.
일반 실행(uvicorn main:app --port 6000)은 이 파일 없이 그대로 동작한다.
"""
import re
import sys
from urllib.parse import quote

import uvicorn
from uvicorn.protocols.http.h11_impl import H11Protocol

REQUEST_LINE = re.compile(rb"(?m)^(GET|HEAD) (.+) (HTTP/1\.[01])\r$")
SAFE = "/?=&%,:;+@!$'()*~"          # 이미 인코딩된 %xx와 주소 구분 기호는 그대로 둔다


def _fix(m):
    return m.group(1) + b" " + quote(m.group(2), safe=SAFE).encode("ascii") + b" " + m.group(3) + b"\r"


class PathFixH11(H11Protocol):
    def data_received(self, data):
        super().data_received(REQUEST_LINE.sub(_fix, data))


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 6000
    uvicorn.run("main:app", host="0.0.0.0", port=port, http=PathFixH11)
