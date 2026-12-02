import json, sys
from pathlib import Path

class Progress:
    def __init__(self, locale='en', enabled=False):
        self.enabled=enabled
        catalog=json.loads((Path(__file__).parent/'installer-languages.json').read_text(encoding='utf-8'))
        self.messages=catalog.get(locale,catalog['en'])
        self.last=None
        self.width=0
        self.tty=sys.stdout.isatty()
    def show(self, stage, done, total, start, end):
        if not self.enabled: return
        done=min(done,total)
        pct=end if not total else start+(end-start)*done//total
        line=f"[{('#'*(pct//5)).ljust(20,'-')}] {pct:3d}%  {self.messages[stage]}"
        if total: line+=f' ({done}/{total})'
        if line != self.last:
            if self.tty:
                print("\r"+line.ljust(self.width), end="\n" if done==total else "", flush=True)
                self.width=0 if done==total else max(self.width,len(line))
            else:
                print(line, flush=True)
            self.last=line
