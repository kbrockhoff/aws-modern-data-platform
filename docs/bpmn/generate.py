#!/usr/bin/env python3
"""Generate the BPMN 2.0 policy-as-code access flows in this folder.

Each flow is one pool with lanes. Layout (BPMN DI) is computed from a
lane and a column per node, so the files open in bpmn.io, Camunda Modeler
or any BPMN 2.0 tool. Edit the flow definitions below and rerun:

    python3 docs/bpmn/generate.py
"""

from __future__ import annotations

import pathlib
from xml.sax.saxutils import escape

OUT = pathlib.Path(__file__).parent

POOL_X, POOL_Y = 20, 20
POOL_LABEL_W = 30
LANE_LABEL_W = 30
LANE_H = 160
COL_W = 170
X0 = POOL_X + POOL_LABEL_W + LANE_LABEL_W + 20
SIZES = {
    "task": (130, 80),
    "userTask": (130, 80),
    "serviceTask": (130, 80),
    "startEvent": (36, 36),
    "endEvent": (36, 36),
    "exclusiveGateway": (50, 50),
    "parallelGateway": (50, 50),
}


class Flow:
    def __init__(self, key: str, title: str, lanes: list[tuple[str, str]], doc: str):
        self.key, self.title, self.doc = key, title, doc
        self.lanes = lanes
        self.lane_idx = {k: i for i, (k, _) in enumerate(lanes)}
        self.nodes: dict[str, dict] = {}
        self.edges: list[dict] = []
        self.back_tracks: dict[str, int] = {}

    # -- building ---------------------------------------------------------
    def node(self, nid, kind, name, lane, col, doc=None, msg=False):
        self.nodes[nid] = dict(id=nid, kind=kind, name=name, lane=lane, col=col, doc=doc, msg=msg)
        return nid

    def user(self, nid, name, lane, col, doc=None):
        return self.node(nid, "userTask", name, lane, col, doc)

    def svc(self, nid, name, lane, col, doc=None):
        return self.node(nid, "serviceTask", name, lane, col, doc)

    def xor(self, nid, name, lane, col):
        return self.node(nid, "exclusiveGateway", name, lane, col)

    def par(self, nid, lane, col):
        return self.node(nid, "parallelGateway", "", lane, col)

    def start(self, nid, name, lane, col, msg=False):
        return self.node(nid, "startEvent", name, lane, col, msg=msg)

    def end(self, nid, name, lane, col, msg=False):
        return self.node(nid, "endEvent", name, lane, col, msg=msg)

    def edge(self, src, tgt, name=None, detour=False):
        """detour: run along the bottom of the source lane, around nodes in between."""
        self.edges.append(dict(id=f"Flow_{len(self.edges) + 1}", src=src, tgt=tgt, name=name,
                               detour=detour))

    def chain(self, *ids):
        for a, b in zip(ids, ids[1:]):
            self.edge(a, b)

    # -- layout -----------------------------------------------------------
    def lane_top(self, lane):
        return POOL_Y + self.lane_idx[lane] * LANE_H

    def bounds(self, nid):
        n = self.nodes[nid]
        w, h = SIZES[n["kind"]]
        cx = X0 + n["col"] * COL_W + 65
        cy = self.lane_top(n["lane"]) + LANE_H / 2
        return cx - w / 2, cy - h / 2, w, h

    def _column_blocked(self, s, t):
        """True if a node sits in the source's column on the way to the target's lane."""
        a, b = self.lane_idx[s["lane"]], self.lane_idx[t["lane"]]
        between = range(min(a, b), max(a, b) + 1)
        return any(n["col"] == s["col"] and n is not s and self.lane_idx[n["lane"]] in between
                   for n in self.nodes.values())

    def waypoints(self, e):
        sx, sy, sw, sh = self.bounds(e["src"])
        tx, ty, tw, th = self.bounds(e["tgt"])
        s, t = self.nodes[e["src"]], self.nodes[e["tgt"]]
        scx, scy, tcx, tcy = sx + sw / 2, sy + sh / 2, tx + tw / 2, ty + th / 2
        if e.get("detour") and t["col"] > s["col"] and tcy <= scy:
            y = self.lane_top(s["lane"]) + LANE_H - 8
            return [(scx, sy + sh), (scx, y), (tcx, y), (tcx, ty + th)]
        if t["col"] > s["col"]:
            if s["lane"] == t["lane"]:
                return [(sx + sw, scy), (tx, tcy)]
            if s["kind"].endswith("Gateway") and not self._column_blocked(s, t):
                # leave a gateway from its top or bottom corner
                out_y = sy if tcy < scy else sy + sh
                return [(scx, out_y), (scx, tcy), (tx, tcy)]
            xm = sx + sw + 20
            return [(sx + sw, scy), (xm, scy), (xm, tcy), (tx, tcy)]
        if t["col"] == s["col"]:
            if tcy < scy:
                return [(scx, sy), (tcx, ty + th)]
            return [(scx, sy + sh), (tcx, ty)]
        # back edge: run along the bottom of the source lane
        k = self.back_tracks.get(s["lane"], 0)
        self.back_tracks[s["lane"]] = k + 1
        y = self.lane_top(s["lane"]) + LANE_H - 8 - 10 * k
        return [(scx, sy + sh), (scx, y), (tcx, y), (tcx, ty + th)]

    # -- output -----------------------------------------------------------
    def xml(self) -> str:
        incoming = {n: [] for n in self.nodes}
        outgoing = {n: [] for n in self.nodes}
        for e in self.edges:
            outgoing[e["src"]].append(e["id"])
            incoming[e["tgt"]].append(e["id"])
        ncols = max(n["col"] for n in self.nodes.values()) + 1
        pool_w = X0 - POOL_X + ncols * COL_W
        pool_h = len(self.lanes) * LANE_H
        proc = f"Process_{self.key}"
        a = escape
        out = [
            '<?xml version="1.0" encoding="UTF-8"?>',
            '<bpmn:definitions xmlns:bpmn="http://www.omg.org/spec/BPMN/20100524/MODEL"'
            ' xmlns:bpmndi="http://www.omg.org/spec/BPMN/20100524/DI"'
            ' xmlns:dc="http://www.omg.org/spec/DD/20100524/DC"'
            ' xmlns:di="http://www.omg.org/spec/DD/20100524/DI"'
            f' id="Definitions_{self.key}" targetNamespace="https://github.com/kbrockhoff/aws-modern-data-platform/bpmn"'
            ' exporter="docs/bpmn/generate.py" exporterVersion="1">',
            f'  <bpmn:collaboration id="Collaboration_{self.key}">',
            f'    <bpmn:participant id="Participant_{self.key}" name="{a(self.title)}" processRef="{proc}" />',
            "  </bpmn:collaboration>",
            f'  <bpmn:process id="{proc}" name="{a(self.title)}" isExecutable="false">',
            f"    <bpmn:documentation>{a(self.doc)}</bpmn:documentation>",
            f'    <bpmn:laneSet id="LaneSet_{self.key}">',
        ]
        for lk, lname in self.lanes:
            out.append(f'      <bpmn:lane id="Lane_{lk}" name="{a(lname)}">')
            for n in self.nodes.values():
                if n["lane"] == lk:
                    out.append(f'        <bpmn:flowNodeRef>{n["id"]}</bpmn:flowNodeRef>')
            out.append("      </bpmn:lane>")
        out.append("    </bpmn:laneSet>")
        for n in self.nodes.values():
            out.append(f'    <bpmn:{n["kind"]} id="{n["id"]}" name="{a(n["name"])}">')
            if n["doc"]:
                out.append(f'      <bpmn:documentation>{a(n["doc"])}</bpmn:documentation>')
            msg_def = None
            if n["msg"]:
                msg_def = f'      <bpmn:messageEventDefinition id="{n["id"]}_msg" />'
            for f in incoming[n["id"]]:
                out.append(f"      <bpmn:incoming>{f}</bpmn:incoming>")
            for f in outgoing[n["id"]]:
                out.append(f"      <bpmn:outgoing>{f}</bpmn:outgoing>")
            if msg_def:
                out.append(msg_def)
            out.append(f'    </bpmn:{n["kind"]}>')
        for e in self.edges:
            name = f' name="{a(e["name"])}"' if e["name"] else ""
            out.append(f'    <bpmn:sequenceFlow id="{e["id"]}"{name} sourceRef="{e["src"]}" targetRef="{e["tgt"]}" />')
        out.append("  </bpmn:process>")
        out.append(f'  <bpmndi:BPMNDiagram id="Diagram_{self.key}">')
        out.append(f'    <bpmndi:BPMNPlane id="Plane_{self.key}" bpmnElement="Collaboration_{self.key}">')
        out.append(f'      <bpmndi:BPMNShape id="Participant_{self.key}_di" bpmnElement="Participant_{self.key}" isHorizontal="true">')
        out.append(f'        <dc:Bounds x="{POOL_X}" y="{POOL_Y}" width="{pool_w}" height="{pool_h}" />')
        out.append("      </bpmndi:BPMNShape>")
        lx = POOL_X + POOL_LABEL_W
        for lk, _ in self.lanes:
            out.append(f'      <bpmndi:BPMNShape id="Lane_{lk}_di" bpmnElement="Lane_{lk}" isHorizontal="true">')
            out.append(f'        <dc:Bounds x="{lx}" y="{self.lane_top(lk)}" width="{pool_w - POOL_LABEL_W}" height="{LANE_H}" />')
            out.append("      </bpmndi:BPMNShape>")
        for n in self.nodes.values():
            x, y, w, h = self.bounds(n["id"])
            out.append(f'      <bpmndi:BPMNShape id="{n["id"]}_di" bpmnElement="{n["id"]}">')
            out.append(f'        <dc:Bounds x="{x:g}" y="{y:g}" width="{w}" height="{h}" />')
            if n["kind"].endswith("Event") and n["name"]:
                out.append(f'        <bpmndi:BPMNLabel><dc:Bounds x="{x - 32:g}" y="{y + h + 4:g}" width="100" height="27" /></bpmndi:BPMNLabel>')
            elif n["kind"].endswith("Gateway") and n["name"]:
                out.append(f'        <bpmndi:BPMNLabel><dc:Bounds x="{x + w + 4:g}" y="{y - 20:g}" width="80" height="27" /></bpmndi:BPMNLabel>')
            out.append("      </bpmndi:BPMNShape>")
        for e in self.edges:
            wps = self.waypoints(e)
            out.append(f'      <bpmndi:BPMNEdge id="{e["id"]}_di" bpmnElement="{e["id"]}">')
            for x, y in wps:
                out.append(f'        <di:waypoint x="{x:g}" y="{y:g}" />')
            if e["name"]:
                (x1, y1), (x2, y2) = wps[0], wps[1]
                lx_, ly_ = (x1 + 6, (y1 + y2) / 2 - 7) if x1 == x2 else ((x1 + x2) / 2 - 10, y1 - 18)
                out.append(f'        <bpmndi:BPMNLabel><dc:Bounds x="{lx_:g}" y="{ly_:g}" width="24" height="14" /></bpmndi:BPMNLabel>')
            out.append("      </bpmndi:BPMNEdge>")
        out += ["    </bpmndi:BPMNPlane>", "  </bpmndi:BPMNDiagram>", "</bpmn:definitions>", ""]
        return "\n".join(out)


# ---------------------------------------------------------------------------
# Shared stages
# ---------------------------------------------------------------------------

def pr_checks(f: Flow, col: int, prev: str, verify_text: str, verify_doc: str,
              translate_text: str, translate_doc: str, fix_text: str) -> tuple[int, str]:
    """CI workflow on the pull request: lint, verify, translate, soundness, diff."""
    f.svc("Lint", "authztools lint cedar", "ci", col,
          "Cedar source lint: wildcards, unguarded attributes, constructs a target cannot express.")
    f.svc("Verify", verify_text, "ci", col + 1, verify_doc)
    f.xor("ProofsOK", "All proofs hold?", "ci", col + 2)
    f.user("FixProof", fix_text, "author", col + 2,
           "A failed proof comes with a confirmed, minimised counterexample (authztools explain). "
           "The merge is blocked until the pull request is fixed.")
    f.svc("Translate", translate_text, "ci", col + 3, translate_doc)
    f.svc("Sound", "Check soundness: target grants nothing the policy denies", "ci", col + 4,
          "Each translation is proved (or exhaustively checked) to be a subset of its policy. "
          "Rules a target cannot express are folded to deny and listed, never widened.")
    f.svc("Diff", "authztools diff: post access diff to the pull request", "ci", col + 5,
          "Who gains or loses which actions on which resources, in readable form.")
    f.edge(prev, "Lint")
    f.chain("Lint", "Verify", "ProofsOK")
    f.edge("ProofsOK", "FixProof", "no")
    f.edge("FixProof", "Write")
    f.edge("ProofsOK", "Translate", "yes")
    f.chain("Translate", "Sound", "Diff")
    return col + 6, "Diff"


def approve_merge(f: Flow, col: int, prev: str, review_text: str, review_doc: str) -> tuple[int, str]:
    f.user("Review", review_text, "approver", col, review_doc)
    f.xor("Approved", "Approved?", "approver", col + 1)
    f.user("Revise", "Address review comments", "author", col + 1)
    f.user("Merge", "Merge to main", "author", col + 2,
           "Branch protection: the ci workflow must pass and an approver other than the author "
           "must approve (compensating control R-1 where that is not possible).")
    f.user("EnvApprove", "Approve deploy run (protected environment)", "approver", col + 3,
           "The apply workflow runs in a protected environment with a required reviewer and no "
           "admin bypass.")
    f.svc("Regenerate", "Regenerate from main with pinned authztools", "apply", col + 4,
          "Deployed configuration is always rebuilt from main by the pinned tool version, never "
          "taken from a branch, a CI artifact or a workstation. Its hash must equal the one CI "
          "verified for the merged commit.")
    f.edge(prev, "Review")
    f.edge("Review", "Approved")
    f.edge("Approved", "Revise", "no")
    f.edge("Revise", "Write")
    f.edge("Approved", "Merge", "yes")
    f.chain("Merge", "EnvApprove", "Regenerate")
    return col + 5, "Regenerate"


EVIDENCE_DOC = (
    "New authztools capability. Whenever a policy is transformed and deployed it writes a signed "
    "(cosign) evidence bundle: source policy and commit hashes; pull request and approvals; "
    "toolchain versions and digests; proof results and counterexamples; translation, soundness and "
    "untranslatable-rule reports; the access diff; the deploy run id and the deployer's role session "
    "(joinable to CloudTrail); and the post-deploy drift result. Extends the existing authztools "
    "report (JSON, SARIF, HTML), whose signing is planned. Supports CC6.1 to CC6.3, CC7.2 and CC8.1.")


def deploy_tail(f: Flow, col: int, prev: str, drift_text: str, drift_doc: str,
                evidence_text: str, end_text: str, end_msg: bool) -> int:
    f.svc("Drift", drift_text, "apply", col, drift_doc)
    f.xor("NoDrift", "Live matches plan?", "apply", col + 1)
    f.svc("Alert", "Alert and open incident; fix through a pull request", "apply", col + 2,
          "Anything authztools did not generate is drift (CC7.2). The finding is part of the evidence.")
    f.svc("Evidence", evidence_text, "apply", col + 3, EVIDENCE_DOC)
    f.svc("StoreEvidence", "Store evidence bundle (Object Lock)", "audit", col + 4,
          "Written to an evidence prefix of the bootstrap log bucket, which survives every destroy. "
          "Only the deployer may add objects there; nobody but LogAdmin and BreakGlass may change "
          "or delete them (SOD-6).")
    f.edge(prev, "Drift")
    f.edge("Drift", "NoDrift")
    f.edge("NoDrift", "Alert", "no")
    f.edge("NoDrift", "Evidence", "yes", detour=True)
    f.edge("Alert", "Evidence")
    f.edge("Evidence", "StoreEvidence")
    f.end("End", end_text, "audit", col + 5, msg=end_msg)
    f.edge("StoreEvidence", "End")
    return col + 6


# ---------------------------------------------------------------------------
# Workflow 1: foundation policy for a single data source
# ---------------------------------------------------------------------------

def foundation() -> Flow:
    f = Flow("foundation", "Workflow 1: Foundation policy for a single data source",
             [("author", "Policy author (data engineer or AI agent)"),
              ("approver", "Approver (data owner and steward)"),
              ("ci", "CI workflow (pull request)"),
              ("apply", "Apply workflow (tenant deployer)"),
              ("source", "Data source (system of record)"),
              ("audit", "Audit evidence store")],
             "The foundation policy is the authority for one data source: which individuals, acting in "
             "which roles, may create, read, update and delete its data and its metadata, and who may "
             "perform governance actions on it. It is verified in CI before merge, then translated to "
             "the source's native controls and deployed. A legacy source that cannot enforce it keeps "
             "the policy as an expected-access baseline: its actual entitlements are compared with the "
             "baseline, and the derived policies (workflow 2) enforce it at the higher layers.")
    f.start("Start", "Foundation access change needed", "author", 0)
    f.user("Write", "Edit foundation policy: individuals in roles; CRUD on data and metadata; governance",
           "author", 1,
           "One Cedar policy set per data source (for example tenants/<name>/policies/sources/<source>). "
           "Principal: an individual acting in a role (the User entity with the active role in context), "
           "so every decision names a person. Actions: create, read, update, delete on data (tables, "
           "columns, rows) and on metadata (schemas, tables, tags, descriptions), and governance "
           "(grant, approve access, classify, set retention, purge, read audit). Resources carry "
           "classification and regulation attributes.")
    f.user("OpenPR", "Open pull request", "author", 2,
           "The pull request is the only way to change the foundation policy.")
    f.chain("Start", "Write", "OpenPR")
    c, p = pr_checks(
        f, 3, "OpenPR",
        "authztools verify: foundation invariants (SymCC, cvc5)",
        "Proved for every individual, role, resource and attribute value, for example: no CRUD without "
        "an active role; PII read only with pii_access; no one both grants and reads (SOD-3); no human "
        "sets classification tags (SOD-5); deletes and purges only by privacy ops.",
        "authztools translate: native controls, or expected-access baseline if legacy",
        "Enforcing sources: PostgreSQL roles, GRANTs and row-level security (planned target); Lake "
        "Formation LF-tags, grants and data cells filters; lakehouse attribute mappings. Legacy "
        "sources: an expected-access baseline (who may do what) to compare with exported "
        "entitlements. The baseline format is new.",
        "Fix foundation policy from counterexample")
    c, p = approve_merge(f, c, p, "Review access diff; approve PR",
                         "The data owner is accountable for the source; the steward approves access. "
                         "They approve the effective access change, not only the code (CC8.1).")
    f.xor("Enforceable", "Source enforces policy?", "apply", c)
    f.svc("ApplyT", "Deploy native controls (terraform apply)", "apply", c + 1,
          "The tenant deployer applies the generated grants; no human role can (SOD-1, SOD-5).")
    f.svc("Legacy", "Legacy: export actual entitlements", "source", c + 1,
          "The policy is not applied to the legacy system. Its current users, roles and permissions "
          "are exported (read-only) for comparison with the baseline.")
    f.svc("Store", "Enforce grants on every request", "source", c + 2,
          "The source authorizes each operation against the individual's role; applications pass "
          "the human's identity through (docs/roles.md section 6a).")
    f.edge(p, "Enforceable")
    f.edge("Enforceable", "ApplyT", "yes")
    f.edge("Enforceable", "Legacy", "no")
    f.edge("ApplyT", "Store")
    deploy_tail(
        f, c + 3, "Store",
        "authztools drift: live grants, or legacy entitlements vs baseline",
        "Enforcing sources: live grants compared with the plan. Legacy sources: exported entitlements "
        "compared with the baseline; every excess entitlement is a finding, and the evidence records "
        "that enforcement is compensated at the higher layers (workflow 2).",
        "authztools evidence (new): signed audit trail bundle",
        "Foundation version published to workflow 2", True)
    f.edge("Legacy", "Drift", detour=True)
    return f


# ---------------------------------------------------------------------------
# Workflow 2: derived policies for higher layers
# ---------------------------------------------------------------------------

def derived() -> Flow:
    f = Flow("derived", "Workflow 2: Derived policies for higher layers (fail fast)",
             [("author", "Definition author (human or AI agent)"),
              ("approver", "Approver (component owner and steward)"),
              ("ci", "CI workflow (pull request build)"),
              ("apply", "Apply workflow (tenant deployer)"),
              ("layers", "Higher layers: data products, APIs, MCP tools, chatbots"),
              ("audit", "Audit evidence store")],
             "Higher layers (data products, APIs, MCP tools, chatbots and agents) get derived policies so "
             "that a request the foundation would deny is denied at the first layer it reaches. New "
             "authztools capabilities generate each derived policy from the foundation policies of every "
             "data source beneath it, as part of the build, so derived policies are never edited by hand "
             "and never committed. They are then verified, translated and deployed like foundation "
             "policies. The foundation remains the final authority at the source; where a source is "
             "legacy and unenforced, the derived layers are the enforcement and the evidence says so.")
    f.start("Start", "Higher-level definition changes", "author", 0)
    f.user("Write", "Edit definition and optional restricting overlay", "author", 1,
           "A data product spec (ODPS/ODCS), an OpenAPI definition, an MCP tool catalog or an agent "
           "registry entry, with the lineage from each operation to the source objects it touches. An "
           "optional hand-written overlay may only restrict further (for example: agents never call "
           "delete tools; rate limits in Dogwood).")
    f.user("OpenPR", "Open pull request", "author", 2)
    f.start("StartFoundation", "Foundation policy pull request (workflow 1)", "ci", 2, msg=True)
    f.xor("Trigger", "", "ci", 3)
    f.chain("Start", "Write", "OpenPR", "Trigger")
    f.edge("StartFoundation", "Trigger")
    f.svc("Collect", "Collect foundation policies and lineage per layer resource", "ci", 4,
          "Inputs: the foundation policy of every source beneath each resource (from the branch under "
          "test), dpspec lineage for data products, operation-to-data mappings for APIs, tool-to-API "
          "mappings for MCP tools, tool lists for chatbots and agents.")
    f.svc("Derive", "authztools derive (new): aggregate foundation policies into derived policies",
          "ci", 5,
          "New authztools capability. For each higher-level resource and action, permits only the "
          "individuals and roles that every underlying foundation permits for the actions it performs "
          "(read through an API means read on each source object it reads), with the strictest "
          "conditions, then applies the overlay. Output: derived Cedar per layer plus a derivation "
          "trace linking each derived rule to the foundation rules it came from.")
    f.edge("Trigger", "Collect")
    f.edge("Collect", "Derive")
    c, p = pr_checks(
        f, 6, "Derive",
        "authztools verify: derived within foundations; overlay only restricts",
        "New proofs: for every principal and request, a derived permit implies the foundation permits of "
        "every underlying source (no layer widens access); the overlay never adds a permit. Also reports "
        "where the derived policy is stricter than the foundations, and which sources are legacy, so "
        "their only enforcement is here.",
        "authztools translate per layer: data product, API, MCP tool, chatbot",
        "Data products: Lake Formation grants per output port and Unified Studio subscription terms "
        "(Redshift planned). APIs: Verified Permissions policy store (planned). MCP tools: AgentCore "
        "Policy (restricted Cedar, claims as tags). Chatbots: AgentCore Runtime authorizer and Policy, "
        "plus the identity assignment manifest.",
        "Fix definition or overlay; or fix foundation (workflow 1)")
    c, p = approve_merge(f, c, p, "Review derived access diff; approve PR",
                         "The component owner approves what the layer exposes; the steward checks it "
                         "against the foundations. A derived change caused by a foundation change is "
                         "reviewed in the same pull request.")
    f.svc("ApplyT", "Deploy derived configs after foundations", "apply", c,
          "In the same apply run, foundation policies deploy first, so no layer is ever ahead of "
          "its sources.")
    f.svc("Load", "Load derived policies at each layer", "layers", c + 1)
    f.edge(p, "ApplyT")
    f.edge("ApplyT", "Load")
    c = deploy_tail(
        f, c + 2, "Load",
        "authztools drift: each layer's live policy vs plan",
        "Reads AgentCore Policy engines, Verified Permissions policy stores, data product grants and "
        "runtime authorizers, and reports anything authztools did not generate.",
        "authztools evidence (new): signed bundle with derivation trace",
        "Derived policies in force", False)
    f.svc("FailFast", "Deny at the first layer; foundation still decides at the source", "layers", c - 2,
          "Run-time behaviour, shown for completeness: a chatbot, tool, API or data product request "
          "the foundation would deny is rejected before it reaches the source, with the individual "
          "and role in the decision log.")
    f.edge("Load", "FailFast")
    f.end("EndFailFast", "Access decided early", "layers", c - 1)
    f.edge("FailFast", "EndFailFast")
    return f


FLOWS = [
    ("01-foundation-policy.bpmn", foundation),
    ("02-derived-policy.bpmn", derived),
]

if __name__ == "__main__":
    for fname, build in FLOWS:
        (OUT / fname).write_text(build().xml())
        print("wrote", OUT / fname)
