import json, subprocess
from sec import ROOT

class Model:
    def __init__(self,ticker,cutoff,mode):
        self.prefix = ROOT/'model_io'/f'{ticker}_{cutoff}_'
        self.mode,self.calls,self.chars = mode,0,0

    def ask(self,step,data):
        prompt = (ROOT/'prompts'/(step+'.txt')).read_text()+'\n'+json.dumps(data,ensure_ascii=False)
        self.calls += 1
        self.chars += len(prompt)
        if self.calls>6 or self.chars>240000:
            raise SystemExit('Model budget exceeded')
        base = str(self.prefix)+step
        self.prefix.parent.mkdir(exist_ok=True)
        output = base+'.out.json'
        if self.mode=='files':
            with open(base+'.prompt.txt','w') as f:
                f.write(prompt)
        else:
            subprocess.run(['codex','exec','--sandbox','read-only','--output-last-message',output,'-'],
                           input=prompt,text=True,check=True)
        try:
            with open(output) as f:
                return json.load(f)
        except FileNotFoundError:
            raise SystemExit('Answer '+base+'.prompt.txt in '+output+' and rerun.')
