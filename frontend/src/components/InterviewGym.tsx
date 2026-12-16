import { useState, useEffect, useRef } from "react";
import { api, SessionSummary, ResumeSummary, JDSummary } from "../lib/api";

const ROUNDS = ["hr", "technical", "coding", "system_design"] as const;
const DIFFS = ["easy", "medium", "hard"] as const;
const ROUND_LABELS: Record<(typeof ROUNDS)[number], string> = {
  hr: "HR interview",
  technical: "Technical questions",
  coding: "Coding exercise",
  system_design: "System design",
};

export default function InterviewGym() {
  const [sessions, setSessions] = useState<SessionSummary[]>([]);
  const [resumes, setResumes] = useState<ResumeSummary[]>([]);
  const [jds, setJds] = useState<JDSummary[]>([]);
  const [activeId, setActiveId] = useState<number | null>(null);
  const [messages, setMessages] = useState<any[]>([]);
  const [status, setStatus] = useState("");
  const [score, setScore] = useState<any>(null);
  const [answer, setAnswer] = useState("");
  const [busy, setBusy] = useState(false);

  // Setup form
  const [round, setRound] = useState<string>("technical");
  const [mode, setMode] = useState<"text" | "voice">("text");
  const [diff, setDiff] = useState("medium");
  const [resumeId, setResumeId] = useState<number | "">("");
  const [jdId, setJdId] = useState<number | "">("");

  const chatEnd = useRef<HTMLDivElement>(null);

  const refreshSessions = async () => {
    const s = await api.listSessions();
    setSessions(s);
  };

  useEffect(() => {
    Promise.all([api.listSessions(), api.listResumes(), api.listJds()]).then(
      ([s, r, j]) => {
        setSessions(s);
        setResumes(r);
        setJds(j);
      }
    );
  }, []);

  useEffect(() => {
    chatEnd.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  const loadSession = async (id: number) => {
    setActiveId(id);
    setScore(null);
    const s = await api.getSession(id);
    setMessages(s.messages || []);
    setStatus(s.status);
    if (s.score) setScore(s.score);
  };

  const createAndStart = async () => {
    setBusy(true);
    try {
      const created = await api.createSession({
        resume_id: resumeId === "" ? undefined : Number(resumeId),
        jd_id: jdId === "" ? undefined : Number(jdId),
        round_type: round,
        mode,
        difficulty: diff,
      });
      await refreshSessions();
      setActiveId(created.id);
      setMessages([]);
      setScore(null);
      setStatus("starting…");
      const res = await api.startSession(created.id);
      setMessages([{ role: "interviewer", content: res.message?.content }]);
      setStatus(res.status);
    } catch (e: any) {
      setStatus(e.message);
    } finally {
      setBusy(false);
    }
  };

  const submitAnswer = async () => {
    if (!activeId || !answer.trim()) return;
    setBusy(true);
    const userMsg = { role: "candidate", content: answer };
    setMessages((m) => [...m, userMsg]);
    setAnswer("");
    try {
      const res = await api.answerSession(activeId, userMsg.content);
      if (res.message) {
        setMessages((m) => [...m, { role: "interviewer", content: res.message.content }]);
      }
      setStatus(res.status);
      if (res.score) setScore(res.score);
      if (res.status === "completed") {
        await refreshSessions();
      }
    } catch (e: any) {
      setStatus(e.message);
    } finally {
      setBusy(false);
    }
  };

  const endRound = async () => {
    if (!activeId) return;
    setBusy(true);
    try {
      const res = await api.endSession(activeId);
      setStatus("completed");
      setScore(res.score);
      await refreshSessions();
    } catch (e: any) {
      setStatus(e.message);
    } finally {
      setBusy(false);
    }
  };

  const onKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
      e.preventDefault();
      submitAnswer();
    }
  };

  return (
    <div className="h-full flex">
      {/* Sidebar */}
      <aside className="w-56 border-r border-border p-3 overflow-y-auto">
        <div className="text-xs font-medium text-muted-foreground mb-2">Sessions</div>
        <ul className="space-y-1">
          {sessions.map((s) => (
            <li key={s.id}>
              <button
                onClick={() => loadSession(s.id)}
                className={`w-full text-left text-sm px-2 py-1.5 rounded ${
                  activeId === s.id ? "bg-accent" : "hover:bg-muted"
                }`}
              >
                <div className="truncate">
                  {s.round_type} · {s.status}
                </div>
                <div className="text-xs text-muted-foreground">
                  {s.started_at ? new Date(s.started_at).toLocaleString() : "—"}
                </div>
              </button>
            </li>
          ))}
        </ul>
      </aside>

      {/* Main */}
      <div className="flex-1 flex flex-col overflow-hidden">
        {/* Setup bar */}
        <div className="p-3 border-b border-border flex flex-wrap gap-2 items-center text-sm bg-card/50">
          <select
            value={round}
            onChange={(e) => setRound(e.target.value)}
            aria-label="Interview round"
            className="interview-select"
          >
            {ROUNDS.map((r) => (
              <option key={r} value={r}>
                {ROUND_LABELS[r]}
              </option>
            ))}
          </select>
          <select
            value={mode}
            onChange={(e) => setMode(e.target.value as any)}
            aria-label="Interview mode"
            className="interview-select"
          >
            <option value="text">Text</option>
            <option value="voice">Voice (soon)</option>
          </select>
          <select
            value={diff}
            onChange={(e) => setDiff(e.target.value)}
            aria-label="Difficulty"
            className="interview-select"
          >
            {DIFFS.map((d) => (
              <option key={d} value={d}>
                {d}
              </option>
            ))}
          </select>
          <select
            value={resumeId}
            onChange={(e) => setResumeId(e.target.value === "" ? "" : Number(e.target.value))}
            aria-label="Resume for interview"
            className="interview-select max-w-[190px]"
          >
            <option value="">No resume</option>
            {resumes.map((r) => (
              <option key={r.id} value={r.id}>
                #{r.id} {r.source_filename || r.kind}
              </option>
            ))}
          </select>
          <select
            value={jdId}
            onChange={(e) => setJdId(e.target.value === "" ? "" : Number(e.target.value))}
            aria-label="Job description for interview"
            className="interview-select max-w-[190px]"
          >
            <option value="">No JD</option>
            {jds.map((j) => (
              <option key={j.id} value={j.id}>
                #{j.id} {j.title || j.company || "JD"}
              </option>
            ))}
          </select>
          <button
            onClick={createAndStart}
            disabled={busy}
            className="px-3 py-1 bg-primary text-primary-foreground rounded disabled:opacity-40"
          >
            New session
          </button>
          {activeId && status !== "completed" && (
            <button
              onClick={endRound}
              disabled={busy}
              className="px-3 py-1 border border-border rounded disabled:opacity-40"
            >
              End & score
            </button>
          )}
          {status && (
            <span className="text-xs text-muted-foreground ml-auto">{status}</span>
          )}
        </div>

        {/* Chat */}
        <div className="flex-1 overflow-y-auto p-4 space-y-3">
          {messages
            .filter((m) => m.role !== "system")
            .map((m, i) => (
              <div
                key={i}
                className={`max-w-[85%] rounded-lg px-3 py-2 text-sm ${
                  m.role === "interviewer"
                    ? "bg-card border border-border"
                    : "bg-primary/15 ml-auto"
                }`}
              >
                <div className="text-[10px] uppercase tracking-wide text-muted-foreground mb-0.5">
                  {m.role}
                </div>
                <div className="whitespace-pre-wrap">{m.content}</div>
              </div>
            ))}
          <div ref={chatEnd} />
        </div>

        {/* Score panel */}
        {score && (
          <div className="border-t border-border p-4 bg-card text-sm space-y-2">
            <div className="font-medium">
              Overall: {score.overall ?? "—"} / 10
            </div>
            {score.scores && (
              <div className="flex flex-wrap gap-3 text-xs text-muted-foreground">
                {Object.entries(score.scores).map(([k, v]) => (
                  <span key={k}>
                    {k}: <strong className="text-foreground">{String(v)}</strong>
                  </span>
                ))}
              </div>
            )}
            {score.summary && <p>{score.summary}</p>}
            {score.improvements?.length > 0 && (
              <ul className="list-disc list-inside">
                {score.improvements.map((imp: string, i: number) => (
                  <li key={i}>{imp}</li>
                ))}
              </ul>
            )}
          </div>
        )}

        {/* Input */}
        {activeId && status !== "completed" && (
          <div className="p-3 border-t border-border flex gap-2">
            <textarea
              value={answer}
              onChange={(e) => setAnswer(e.target.value)}
              onKeyDown={onKeyDown}
              rows={2}
              placeholder="Your answer… (Ctrl+Enter to send)"
              className="flex-1 bg-muted border border-border rounded px-3 py-2 text-sm outline-none focus:ring-1 focus:ring-primary resize-none"
              disabled={busy}
            />
            <button
              onClick={submitAnswer}
              disabled={busy || !answer.trim()}
              className="px-4 py-2 bg-primary text-primary-foreground rounded text-sm disabled:opacity-40 self-end"
            >
              Send
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
