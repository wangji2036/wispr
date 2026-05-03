import sys
sys.stdout.reconfigure(encoding="utf-8")
from transcribe_core.vocab import parse_vocab_lines, apply_corrections, Vocabulary

sample = """
# test
Typeless
NU17112
泰勒斯 -> Typeless
灌篮 -> 掼蛋
"""
hot, cor = parse_vocab_lines(sample.splitlines())
print("hotwords:", hot)
print("corrections:", cor)
v = Vocabulary(hotwords=tuple(hot), corrections=tuple(cor))
test_in = "我用泰勒斯做听写,然后打了灌篮"
print("before:", test_in)
print("after :", apply_corrections(test_in, v))