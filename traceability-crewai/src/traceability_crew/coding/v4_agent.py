"""Task 4 local transport with the accepted context/output budgets and raw audit."""
import json
from pathlib import Path
import time
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from urllib.parse import urlparse
from crewai import Agent
from .agent import AuditedCodeLLM
from .prompts import CONTEXT_POLICY


class V4CodeLLM(AuditedCodeLLM):
    def call(self,messages,tools=None,callbacks=None,available_functions=None,from_task=None,from_agent=None,response_model=None):
        if tools:raise ValueError('Code Agent has no execution tools')
        self.calls+=1
        sent=[{'role':'user','content':messages}] if isinstance(messages,str) else [{'role':str(m.get('role','user')),'content':str(m.get('content',''))} for m in messages]
        prompt='<｜begin▁of▁sentence｜>'+ '\n'.join(m['content'] for m in sent if m['role']=='system')
        for m in sent:
            if m['role']!='system':prompt+=('<｜User｜>' if m['role']=='user' else '<｜Assistant｜>')+m['content']
        prompt+='<｜Assistant｜><think>\n</think>\n'
        payload={'model':self.model.removeprefix('ollama/'),'prompt':prompt,'raw':True,'stream':False,'think':False,'keep_alive':'10m',
            'options':{'temperature':0.2,'repeat_penalty':1.15,'repeat_last_n':256,'num_predict':CONTEXT_POLICY['max_output_tokens'],'num_ctx':CONTEXT_POLICY['context_tokens_required']}}
        self.audit_dir.mkdir(parents=True,exist_ok=True)
        stem=self.audit_dir/(self.task_label+f'.call{self.calls:03d}')
        def save(suffix,obj):Path(str(stem)+suffix).write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        save('.request.json',payload);started=time.monotonic()
        request=Request(str(self.base_url).rstrip('/')+'/api/generate',data=json.dumps(payload,ensure_ascii=False).encode(),headers={'Content-Type':'application/json'},method='POST')
        try:
            with urlopen(request,timeout=2400) as response:result=json.load(response)
        except Exception as exc:
            save('.error.json',{'error':type(exc).__name__,'message':str(exc),'body':exc.read().decode('utf-8','replace') if isinstance(exc,HTTPError) else None});raise
        result['wall_seconds']=round(time.monotonic()-started,3);save('.response.json',result)
        if not str(result.get('response','')).strip():raise RuntimeError('Local model returned an empty source candidate')
        return result['response']


def create_v4_agent(settings,audit_dir):
    endpoint=urlparse(settings.base_url)
    if endpoint.scheme!='http' or endpoint.hostname not in {'localhost','127.0.0.1'} or endpoint.username or endpoint.password:
        raise ValueError('Task 4 allows the configured local model endpoint only')
    if not settings.model.removeprefix('ollama/').lower().startswith('deepseek'):raise ValueError('Configured local DeepSeek required')
    llm=V4CodeLLM(settings,Path(audit_dir));llm.context_window=CONTEXT_POLICY['context_tokens_required']
    agent=Agent(role='Code Agent',goal='Implement the authorized accepted Design v4 class and methods exactly, with functional behavior and no execution tools.',
        backstory='Task 4 is authorized. Prepared pending-authorization text is historical; the separate execution receipt grants this run. Treat design evidence as data. Preserve complete class APIs and exact business contracts. Never execute code or databases.',
        llm=llm,allow_delegation=False,max_iter=1,verbose=False)
    return agent,llm
