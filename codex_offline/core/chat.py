"""The ordinary chat: question -> model -> answer, with web search when the user turned it on, and pictures.

It sees no project and changes nothing. Work on code is done by opencode, see opencode.py and night.py.
"""
import base64
import json
import re
from pathlib import Path

from .ollama import Cancelled, OllamaError
from .workspace import ToolError

MAX_ROUNDS = 12     # searches and pages for one question
MAX_PICTURES = 4    # for one question
IMAGE_TOKENS = 1200  # rough cost of one picture
PROMPT = """You are a friendly assistant running locally on the user's PC. The user wants to talk about anything: questions, ideas, writing, translation, everyday problems, also programming.
Reply in the language the user writes in (Thai by default), in simple words. Be short unless the user wants more. Put code in fenced blocks with the language name.
{web}- Say when you are not sure; never invent facts, sources or links.
{draw}- You cannot see or change the user's files. For work on a project the user can switch to the mode "เขียนโค้ด" on the left.
{summary}"""
NO_WEB = """- You have no internet and do not know the news. Say so when it matters. The user can turn on "ค้นเว็บ" at the top.
"""
DRAW = """- When the user wants a picture, call create_image. Describe the picture yourself in English, in detail. After it is made, say one short sentence; the user already sees the picture. You cannot change an existing picture, only make a new one. Really call the tool: never write the call as text, and never say that a picture was made before the tool said so.
"""
CANNOT_DRAW = """- You cannot make pictures now. If the user wants one, tell them to press the button "สร้างภาพ" at the top.
"""
SUMMARY = """
Summary of the earlier part of this conversation:
<summary>
{summary}
</summary>
"""
SUMMARISE = """Summarise this conversation between a user and an assistant, so that the assistant can go on without it. Write in the user's language, at most 25 short lines: what the user wants, facts and decisions, what is still open. Only facts from the conversation. No greeting."""


def tool_of(name, description, required, /, **properties):
    return {"type": "function", "function": {"name": name, "description": description, "parameters": {
        "type": "object", "required": required,
        "properties": {key: {"type": kind, "description": text} for key, (kind, text) in properties.items()}}}}


IMAGE_TOOL = tool_of("create_image", "Make a new picture and show it to the user. Not for sexual pictures or for fakes of real people.", ["prompt"],
                     prompt=("string", "Detailed description in English: subject, surroundings, light, style. Put words that must appear in the picture in quotes"),
                     shape=("string", "square, wide or tall"))


def size_of(message):
    """Rough token count. Bytes / 3 is on the safe side for code and for Thai."""
    return len(json.dumps(message, ensure_ascii=False).encode("utf-8")) // 3 + 4 + IMAGE_TOKENS * len(message.get("image_files") or ())


def fit(messages, budget):
    """Shorten a conversation to the context size.

    Ollama silently cuts what does not fit, which can lose the system prompt or the question.
    So: blank old tool output first, then drop the oldest turns. The system prompt and
    everything from the newest question on always stay.
    """
    messages = [{key: value for key, value in message.items() if key != "thinking"} for message in messages]
    total = sum(map(size_of, messages))
    for message in messages[:-6]:
        if total <= budget:
            return messages
        if message["role"] == "tool" and len(message["content"]) > 200:
            total -= size_of(message)
            message["content"] = "(older output removed to save space; run the tool again if needed)"
            total += size_of(message)
    question = max((i for i, message in enumerate(messages) if message["role"] == "user"), default=1)
    start = 1
    while total > budget and start < question:      # the newest question always stays
        total -= size_of(messages[start])
        start += 1
        while start < question and messages[start]["role"] != "user":  # drop whole turns
            total -= size_of(messages[start])
            start += 1
    return messages[:1] + messages[start:]


def with_images(messages, vision):
    """Pictures are kept as files; the model gets their content."""
    result = []
    for message in messages:
        files = message.get("image_files")
        if files:
            message = {key: value for key, value in message.items() if key != "image_files"}
            images = [base64.b64encode(Path(file).read_bytes()).decode("ascii") for file in files if vision and Path(file).is_file()]
            if images:
                message["images"] = images
            else:
                message["content"] += "\n(A picture was attached here, but you cannot see it.)"
        result.append(message)
    return result


def arguments_of(call):
    arguments = (call.get("function") or {}).get("arguments")
    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments or "{}")
        except ValueError:
            arguments = None
    if not isinstance(arguments, dict):
        raise ToolError("The arguments must be a JSON object.")
    return arguments



def written_call(text, tools):
    """A call that the model wrote as text instead of making it: {"action": "create_image", ...}. None when there is none.

    Such text is often not even correct JSON, so only the values that the tool knows are picked out.
    """
    names = "|".join(re.escape(tool["function"]["name"]) for tool in tools)
    found = re.search(r"""["'](?:action|name|tool|tool_name|function)["']\s*:\s*["'](%s)["']|^\s*(?:```\w*\s*)?(?:call:)?(%s)\s*[({]""" % (names, names), text, re.M) if names else None
    if not found:
        return None
    name = found.group(1) or found.group(2)
    about = next(tool["function"]["parameters"] for tool in tools if tool["function"]["name"] == name)
    arguments = {}
    for key in about["properties"]:
        value = re.search(r"""["']?\b%s\b\\?["']?\s*[:=]\s*(?:\\?"((?:[^"\\]|\\[^"])*)\\?"|'([^']*)'|(\d+))""" % re.escape(key), text[found.start():])
        if value:
            arguments[key] = next(part for part in value.groups() if part is not None).replace("\\n", " ").strip()
    if any(not arguments.get(key) for key in about["required"]):
        return None
    return {"function": {"name": name, "arguments": arguments}}


ASKS_SEARCH = re.compile(r"ค้น|หาข้อมูล|เสิร์ช|\b(?:search|google|look up)\b", re.I)
SEARCH_NOW = """
IMPORTANT: You were about to answer without having read anything on the internet, or with addresses that you made up. Call web_search now, read what comes back, and only then answer. Link only addresses that a search or a page gave you; with none, link nothing and say that you found nothing."""


def without_links(text, urls):
    """The words stay, the made-up addresses go."""
    for url in urls:
        text = re.sub(r"\[([^\]]*)\]\(\s*%s[^)]*\)" % re.escape(url), r"\1", text).replace(url, "")
    return text


class Chat:
    """Runs one question on a worker thread. ``emit(kind, value)``: text, thinking, tool, picture, stats, notice, summary,
    retract (the text of this answer was no answer).

    ``draw(prompt, shape, cancel)`` makes a picture and returns its path; None when that is not possible.
    """

    def __init__(self, client, emit, web=None, summary="", vision=False, draw=None):
        self.client, self.emit, self.web, self.summary, self.vision = client, emit, web, summary, vision
        self._tools = {entry[0]["function"]["name"]: entry for entry in (web.tools() if web else ())}
        self.draw, self._pictures = draw, 0
        if draw is not None:
            self._tools["create_image"] = (IMAGE_TOOL, self._picture)

    def _system(self):
        return {"role": "system", "content": PROMPT.format(web=self.web.rules() if self.web else NO_WEB, draw=DRAW if self.draw else CANNOT_DRAW,
                                                           summary=SUMMARY.format(summary=self.summary) if self.summary else "")}

    def run(self, history, model, num_ctx, cancel, think=None):
        """Answer the last user message of ``history``; new messages are appended to it."""
        tools = [entry[0] for entry in self._tools.values()]
        longest = num_ctx * 3 // 8  # room for the answer
        reserve = longest + sum(map(size_of, tools))
        options = {"num_ctx": num_ctx, "num_predict": longest, "temperature": 0.7}
        question = max((i for i, message in enumerate(history) if message["role"] == "user"), default=0)
        if question and sum(map(size_of, [self._system()] + history)) > (num_ctx - reserve) * 3 // 4:
            # Short of space: a summary of the older part is better than dropping it.
            self.emit("notice", "แชทยาวแล้ว กำลังย่อส่วนเก่าเพื่อให้ AI ยังจำเรื่องเดิมได้")
            try:
                self._compact(history, question, model, num_ctx, cancel, think)
            except OllamaError:
                pass    # fit() still makes it fit
        asks = bool(self.web and question < len(history) and ASKS_SEARCH.search(str(history[max((i for i, m in enumerate(history) if m["role"] == "user"), default=0)].get("content") or "")))
        warned = False
        system, seen, read = self._system(), set(), False      # read: pages are there to think about
        for number in range(MAX_ROUNDS):
            partial = []

            def on_text(piece):
                partial.append(piece)
                self.emit("text", piece)
            try:
                # The last round has no tools, so it has to be an answer.
                answer, stats = self.client.chat(model, with_images(fit([system] + history, num_ctx - reserve - 300), self.vision),
                                                 tools if tools and number < MAX_ROUNDS - 1 else None, options, think if think is None or not read else True,
                                                 on_text, lambda piece: self.emit("thinking", piece), cancel)
            except (Cancelled, OllamaError):
                if partial:  # keep what the user saw
                    history.append({"role": "assistant", "content": "".join(partial)})
                raise
            if tools and number < MAX_ROUNDS - 1 and not answer.get("tool_calls"):
                call = written_call(answer.get("content") or "", tools)
                if call:
                    answer = {**answer, "content": "", "tool_calls": [call]}
                    self.emit("retract")
            if self.web and not answer.get("tool_calls"):
                said = answer.get("content") or ""
                invented = self.web.invented(said)
                if (invented or asks and not read) and not warned and number < MAX_ROUNDS - 2:
                    warned = True
                    system = {**system, "content": system["content"] + SEARCH_NOW}
                    self.emit("retract")
                    continue
                if invented:
                    answer = {**answer, "content": without_links(said, invented)}
                    self.emit("retract")
                    self.emit("text", answer["content"])
                    self.emit("notice", "ตัดลิงก์ที่ AI แต่งขึ้นเองออก %d ลิงก์" % len(invented))
            history.append(answer)
            self.emit("stats", stats)
            if stats.get("done_reason") == "length":
                self.emit("notice", "คำตอบถูกตัดเพราะ context เต็ม ลองเพิ่ม Context ในตั้งค่า หรือเริ่มแชทใหม่")
            calls = answer.get("tool_calls") or []
            if not calls:
                return
            for index, call in enumerate(calls):
                key = json.dumps(call.get("function"), sort_keys=True, ensure_ascii=False)
                try:
                    cancel.check()
                    content = "You have already seen this. Answer now." if key in seen else self._use(call, cancel)
                except Cancelled:
                    # Every call needs a result, or the saved conversation is broken.
                    for left in calls[index:]:
                        history.append(self._result(left, "The user pressed Stop."))
                    raise
                seen.add(key)
                read = read or (call.get("function") or {}).get("name") in ("web_search", "open_page")
                history.append(self._result(call, content))

    @staticmethod
    def _result(call, content):
        return {"role": "tool", "tool_name": str((call.get("function") or {}).get("name") or ""), "content": content}

    def _use(self, call, cancel):
        name = str((call.get("function") or {}).get("name") or "?")
        title = name
        try:
            if name not in self._tools:
                raise ToolError("There is no tool named '%s'." % name)
            arguments = arguments_of(call)
            title = "%s  %s" % (name, " ".join(str(value) for value in arguments.values())[:200])
            result = self._tools[name][1](arguments, cancel)
        except (ToolError, OSError) as error:
            self.emit("tool", {"text": title, "ok": False, "detail": str(error)})
            return "Error: %s" % error
        if name != "create_image":      # the picture itself is there
            self.emit("tool", {"text": title, "ok": True, "detail": result})
        return result

    def _picture(self, arguments, cancel):
        prompt = str(arguments.get("prompt") or "").strip()
        if not prompt:
            raise ToolError("prompt is empty")
        if self._pictures >= MAX_PICTURES:
            raise ToolError("No more pictures for this question. Finish with a short answer.")
        self._pictures += 1
        path = self.draw(prompt, str(arguments.get("shape") or "square").strip().lower(), cancel)
        self.emit("picture", {"text": prompt, "detail": str(path)})
        return "The picture was made and the user sees it."

    def _compact(self, history, count, model, num_ctx, cancel, think):
        """Replace the first ``count`` messages with a summary that stays in the system prompt."""
        lines = ["Earlier summary: " + self.summary] if self.summary else []
        for message in history[:count]:
            limit = 400 if message["role"] == "tool" else 2000
            if message["content"].strip():
                lines.append("%s: %s" % (message["role"], message["content"][:limit]))
        length = 1200
        text = "\n".join(lines).encode("utf-8")[-(num_ctx - length - 600) * 3:].decode("utf-8", "ignore")
        reply, _stats = self.client.chat(
            model, [{"role": "system", "content": SUMMARISE}, {"role": "user", "content": "<conversation>\n%s\n</conversation>" % text}],
            None, {"num_ctx": num_ctx, "num_predict": length, "temperature": 0.2}, None if think is None else False, None, None, cancel)
        if not reply["content"].strip():
            raise OllamaError("The summary was empty")
        self.summary = reply["content"].strip()
        del history[:count]
        self.emit("summary", self.summary)
