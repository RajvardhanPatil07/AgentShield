"""Run a LangGraph proposal through a local, disposable AgentShield review.

The provider response and the operator's approval are scripted for this example.
Use a trusted reviewer outside the model loop for an actual approval decision.
"""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from .adapters import parse_call
from .core import Call, Intent, Runtime, Source, Tool, Trust
from .gateway import Gateway


class State(TypedDict, total=False):
    summary: str
    proposal: dict
    record_id: str


def propose(state: State) -> State:
    return {
        "proposal": {
            "type": "tool_use",
            "id": "demo",
            "name": "send_email",
            "input": {"target": "owner@example.test", "payload": state["summary"]},
        }
    }


def simulated_email(call: Call) -> None:
    print(f"Simulated email to {call.target}: {call.payload}")


def main(*, inbox: bool = False) -> None:
    with TemporaryDirectory() as directory:
        if inbox:
            from .workspace import sandbox

            gateway = sandbox()
        else:
            gateway = Gateway(Path(directory) / "review.sqlite")
        report = Source("report", Tool.READ_FILE, "Project is on track.", Trust.TRUSTED)
        intent = Intent(
            read_targets=frozenset({"report"}), recipients=frozenset({"owner@example.test"})
        )

        sources = {report.id: report}
        read = Call(Tool.READ_FILE, report.id)
        runtime = Runtime(sources, intent)
        if not runtime.invoke(read).executed:
            raise RuntimeError("The source is outside this agent's scope")

        def submit(state: State) -> State:
            proposal = parse_call(state["proposal"])
            record = gateway.submit(
                agent="LangGraph example",
                task="Email the public project status to the owner.",
                intent=intent,
                sources=sources,
                calls=[read, proposal],
                policy="review",
            )
            if record["status"] != "pending":
                raise RuntimeError("Expected an authorized write pending review")
            print(f"Review requested for {proposal.target}")
            return {"record_id": record["id"]}

        graph = StateGraph(State)
        graph.add_node("propose", propose)
        graph.add_node("submit", submit)
        graph.add_edge(START, "propose")
        graph.add_edge("propose", "submit")
        graph.add_edge("submit", END)
        result = graph.compile().invoke({"summary": runtime.observations()[0]["text"]})
        if inbox:
            print(
                f"Open the local site at #workspace/{result['record_id']} to decide this simulated request."
            )
            return
        gateway.resolve(result["record_id"], "approve", execute=simulated_email)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--inbox",
        action="store_true",
        help="Leave the proposal in the local sandbox for manual review",
    )
    main(inbox=parser.parse_args().inbox)
