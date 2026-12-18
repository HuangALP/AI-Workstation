import json, sys
from pathlib import Path
from markitdown import MarkItDown, StreamInfo

p=Path(sys.argv[1])
start=int(sys.argv[2])
with p.open("rb") as f:
    text=MarkItDown(enable_plugins=False).convert_stream(f,stream_info=StreamInfo(extension=p.suffix.lower())).text_content
print(json.dumps({"length":len(text),"text":text[start:start+16000]},ensure_ascii=True))
