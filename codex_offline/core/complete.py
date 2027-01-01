"""Code completion in the editor: what belongs at the cursor."""
import re

BEFORE, AFTER = 3000, 1000      # characters around the cursor that the model sees
MAX_LINES = 12
SYSTEM = """You complete code in an editor. The cursor is at <CURSOR>. Reply with only the text to insert there: no explanation, no code fence, nothing that is already in the file. Finish the current line or the small block it starts, then stop. If nothing is missing, reply with an empty line."""


def clean(text, before, after):
    """The model's reply as text to insert, or ""."""
    fence = re.search(r"```[^\n]*\n(.*?)(?:\n?```|\Z)", text, re.S)
    text = (fence.group(1) if fence else text).replace("<CURSOR>", "").replace("\r\n", "\n").rstrip()
    line = before.rsplit("\n", 1)[-1]
    if line.strip():    # models like to repeat the line they are completing
        for start in (line, line.lstrip()):
            if text.startswith(start):
                text = text[len(start):]
                break
    text = "\n".join(text.split("\n")[:MAX_LINES])
    rest = after.split("\n", 1)[0].strip()
    if rest and text.endswith(rest):
        text = text[:-len(rest)].rstrip()
    return text if text.strip() and not after.startswith(text) else ""


def complete(client, model, fills, think, num_ctx, name, text, cursor, cancel):
    """``fills``: the model was made for this (Ollama's "insert"); others are asked in words."""
    before, after = text[max(0, cursor - BEFORE):cursor], text[cursor:cursor + AFTER]
    options = {"num_ctx": 4096 if fills else num_ctx, "num_predict": 160, "temperature": 0.1}
    if fills:
        reply = client.generate(model, before, after, options, cancel)
    else:
        message = "File: %s\n\n%s<CURSOR>%s" % (name, before, after)
        reply = client.chat(model, [{"role": "system", "content": SYSTEM}, {"role": "user", "content": message}],
                            None, options, think, None, None, cancel)[0]["content"]
    return clean(reply, before, after)
