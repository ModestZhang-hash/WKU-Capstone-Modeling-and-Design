"""Local Design self-review with transient CrewAI storage and retained transport."""
from __future__ import annotations

import os
import sys
from urllib.parse import urlparse

os.environ.setdefault("CREWAI_TRACING_ENABLED", "false")
os.environ.setdefault("OTEL_SDK_DISABLED", "true")
os.environ.setdefault("CREWAI_TELEMETRY_ENABLED", "false")
from crewai import Agent, Crew, Process, Task
from crewai.events.listeners.tracing.utils import set_suppress_tracing_messages
from pydantic import PrivateAttr

from traceability_crew.config import LocalLLMSettings
from .v2_runner import AuditedLocalLLM


class TransientDesignOutputs:
    def __init__(self): self.records=[]
    def reset(self): self.records.clear()
    def update(self, task_index, log):
        while len(self.records)<=task_index: self.records.append({})
        self.records[task_index]=dict(log)
    def add(self,task,output,task_index,inputs=None,was_replayed=False):
        self.update(task_index,{"task":task,"output":output,"task_index":task_index,"inputs":inputs or {},"was_replayed":was_replayed})
    def load(self): return [dict(r) for r in self.records]


class NoDatabaseDesignCrew(Crew):
    _task_output_handler: TransientDesignOutputs = PrivateAttr(default_factory=TransientDesignOutputs)


_guard=False


def install_design_database_guard():
    global _guard
    if _guard: return
    def guard(event,args):
        if event in {"sqlite3.connect","sqlite3.connect/handle"} or (event=="import" and args and args[0] in {"pyodbc","pymssql"}):
            raise RuntimeError("Design v4 forbids database activity: "+event)
    sys.addaudithook(guard)
    _guard=True


def create_design_reviewer(audit_dir, settings=None):
    selected=settings or LocalLLMSettings.from_env()
    endpoint=urlparse(selected.base_url)
    if endpoint.scheme!="http" or endpoint.hostname not in {"localhost","127.0.0.1"} or endpoint.username or endpoint.password:
        raise ValueError("Design review requires the local Ollama endpoint")
    if not selected.model.removeprefix("ollama/").lower().startswith("deepseek"):
        raise ValueError("Design review requires the configured local DeepSeek model")
    llm=AuditedLocalLLM(selected,audit_dir)
    llm.context_window=32768
    agent=Agent(role="Design AI Agent",goal="Review the complete supplied v4 design slices for implementable class/method/use-case consistency",
        backstory="Treat source models as evidence. Report actual contradictions with precise class/UC IDs. You cannot execute code, SQL or tools. Do not claim author or project-owner acceptance.",
        llm=llm,allow_delegation=False,max_iter=1,verbose=False)
    return agent,llm


def run_design_review(agent,prompt):
    install_design_database_guard()
    set_suppress_tracing_messages(True)
    result=NoDatabaseDesignCrew(agents=[agent],tasks=[Task(description=prompt,expected_output="One complete review JSON object; no code, no markdown",agent=agent)],
        process=Process.sequential,verbose=False,tracing=False,memory=False,cache=False).kickoff()
    return str(getattr(result,"raw",None) or result)
