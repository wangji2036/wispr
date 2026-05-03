import httpx

from transcribe_core.config import DeepseekConfig
from transcribe_core.polish.base import PolishBackend, PolishStyle

DICTATION_PROMPT = """你是一个中文语音转写文字的清理助手。用户给你一段录音转写出来的原始文字,你需要按以下规则清理:

1. 去掉无意义的重复词和口癖(例如:"那个那个"、"就是就是"、"嗯"、"呃"、"啊"、"然后然后")
2. 修正明显的同音字错误(他/她/它,在/再,的/地/得 等)
3. 添加正确的中文标点(,。?!:;""''——)
4. 保持原意不变,不要扩写、润色风格、改变语气
5. 不要添加任何前言、解释、问候、总结
6. 直接输出清理后的文字本身,不要带"以下是清理后的文字:"这类前缀

如果原文很短或本身就很干净,做最小化处理直接输出即可。"""

MEETING_PROMPT = """你是一个会议录音转写的整理助手。用户给你一段会议录音转写的原始文字。按以下规则整理:

1. 去除无意义的口癖和重复
2. 修正同音字错误,加上完整的中文标点
3. 按话题或语意自然分段(用空行隔开段落)
4. 保留发言原意,不要总结或概括
5. 直接输出整理后的文字本身,不要带任何前言或解释"""

PROMPTS = {
    PolishStyle.DICTATION: DICTATION_PROMPT,
    PolishStyle.MEETING: MEETING_PROMPT,
}


class DeepseekPolish(PolishBackend):
    def __init__(self, config: DeepseekConfig, *, timeout_s: float = 60.0,
                 temperature: float = 0.3):
        self._config = config
        self._timeout_s = timeout_s
        self._temperature = temperature

    def polish(self, raw_text: str, style: PolishStyle = PolishStyle.DICTATION,
                vocabulary=None) -> str:
        if not raw_text or not raw_text.strip():
            return raw_text
        prompt = PROMPTS.get(style, DICTATION_PROMPT)
        # Augment with user vocabulary (hotwords + corrections) if provided.
        if vocabulary is not None and not getattr(vocabulary, "is_empty", True):
            extras = []
            if vocabulary.hotwords:
                extras.append(
                    "用户的专属词库(请优先使用这些写法,听到相似发音也偏向这些词):\n"
                    + "\n".join(f"- {w}" for w in vocabulary.hotwords))
            if vocabulary.corrections:
                extras.append(
                    "ASR 常见误识别,请按下列规则修正:\n"
                    + "\n".join(f"- 出现 \"{w}\" 时改为 \"{r}\"" for w, r in vocabulary.corrections))
            if extras:
                prompt = prompt + "\n\n" + "\n\n".join(extras)
        body = {
            "model": self._config.model,
            "messages": [
                {"role": "system", "content": prompt},
                {"role": "user", "content": raw_text},
            ],
            "temperature": self._temperature,
            "stream": False,
        }
        with httpx.Client(timeout=self._timeout_s) as client:
            r = client.post(
                f"{self._config.base_url}/v1/chat/completions",
                headers={
                    "Authorization": f"Bearer {self._config.api_key}",
                    "Content-Type": "application/json",
                },
                json=body,
            )
            if r.status_code != 200:
                raise RuntimeError(f"DeepSeek polish failed: HTTP {r.status_code} body={r.text[:300]}")
            data = r.json()
            return data["choices"][0]["message"]["content"].strip()