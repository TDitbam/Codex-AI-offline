"""Names that the parts of the backend share."""

MODES = {"chat": "model", "code": "model_code", "night": "model_night"}      # mode: where its model is saved
WEB = {"chat": "web", "code": "web_code", "night": "web_code"}      # where the switch of the web search is saved
CONTEXT_SIZES = (8192, 16384, 32768, 65536, 131072)
LEAST_CONTEXT = 16384       # for opencode: its own instructions are long
# The first one that is there; 9b is the largest of them that fits a graphics card with 8 GB.
PREFERRED = {"chat": ("qwen3.5:4b", "qwen3.5:9b"), "code": ("qwen3.5:9b", "qwen3.5:4b"), "night": ("qwen3.5:9b", "qwen3.5:4b")}
NO_AGENT = ("qwen2.5-coder",)       # Ollama says that they can use tools, but with opencode they only write the call as text: 0 of 5 jobs
CLOUD_FIRST = ("opencode/deepseek-v4.1-flash-free", "opencode/hy4-flash-free", "opencode/big-pickle")     # tried, and the first two say that they keep nothing
HELPER = "gemma4:12b"      # steps in when the model of the night goes wrong
MAX_ROWS = 400              # a whole night in one chat would be slow
# What keys can do everywhere.
KEY_ACTIONS = {"app_show": "แสดง / ซ่อนหน้าต่าง", "chat_new": "แชทใหม่", "ai_stop": "หยุด AI", "web_toggle": "ค้นเว็บ เปิด / ปิด",
               "tts_toggle": "เสียงแจ้งเตือน เปิด / ปิด"}
OFFLINE = "ติดต่อ Ollama ไม่ได้ กด \"เปิด Ollama\" หรือเปิดโปรแกรม Ollama เอง"
