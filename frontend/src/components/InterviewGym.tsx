import { useState, useEffect, useRef } from "react";
import { api, SessionSummary, ResumeSummary, JDSummary } from "../lib/api";
import { ChevronDown, ChevronRight, Clock3, MessageSquare, Mic, Plus, Send, Trash2 } from "lucide-react";

const ROUNDS = ["hr", "technical", "coding", "system_design"] as const;
const DIFFS = ["easy", "medium", "hard"] as const;
const ROUND_LABELS: Record<(typeof ROUNDS)[number], string> = {
  hr: "HR interview", technical: "Technical", coding: "Coding", system_design: "System design",
};

export default function InterviewGym() {
  const [sessions, setSessions] = useState<SessionSummary[]>([]);
  const [resumes, setResumes] = useState<ResumeSummary[]>([]);
  const [jds, setJds] = useState<JDSummary[]>([]);
  const [activeId, setActiveId] = useState<number | null>(null);
  const [messages, setMessages] = useState<any[]>([]);
  const [status, setStatus] = useState("");
  const [score, setScore] = useState<any>(null);
  const [scoreOpen, setScoreOpen] = useState(true);
  const [answer, setAnswer] = useState("");
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState("");
  const [retryLoadId, setRetryLoadId] = useState<number | null>(null);
  const [setupOpen, setSetupOpen] = useState(true);
  const [historyOpen, setHistoryOpen] = useState(true);

  const [round, setRound] = useState<string>("technical");
  const [mode, setMode] = useState<"text" | "voice">("text");
  const [diff, setDiff] = useState("medium");
  const [resumeId, setResumeId] = useState<number | "">("");
  const [jdId, setJdId] = useState<number | "">("");
  const chatEnd = useRef<HTMLDivElement>(null);
  const answerRef = useRef<HTMLTextAreaElement>(null);

  const refreshSessions = async () => setSessions(await api.listSessions());

  useEffect(() => {
    Promise.all([api.listSessions(), api.listResumes(), api.listJds()]).then(([s, r, j]) => {
      setSessions(s); setResumes(r); setJds(j);
    }).catch((error) => setStatus(error.message));
  }, []);

  useEffect(() => { chatEnd.current?.scrollIntoView({ behavior: "smooth" }); }, [messages, score]);

  const loadSession = async (id: number) => {
    setActionError(""); setRetryLoadId(null);
    setBusy(true);
    try {
      const s = await api.getSession(id);
      setActiveId(id); setMessages(s.messages || []); setStatus(s.status); setScore(s.score || null);
      setScoreOpen(Boolean(s.score)); setSetupOpen(false);
    } catch (error: any) {
      setActionError(`Could not load this interview: ${error.message || "Please try again."}`);
      setRetryLoadId(id);
    }
    finally { setBusy(false); }
  };

  const createAndStart = async () => {
    setBusy(true);
    try {
      const created = await api.createSession({
        resume_id: resumeId === "" ? undefined : Number(resumeId),
        jd_id: jdId === "" ? undefined : Number(jdId), round_type: round, mode, difficulty: diff,
      });
      setActiveId(created.id); setMessages([]); setScore(null); setStatus("Starting interview…");
      const res = await api.startSession(created.id);
      setMessages([{ role: "interviewer", content: res.message?.content }]);
      setStatus(res.status); setSetupOpen(false);
      await refreshSessions();
      answerRef.current?.focus();
    } catch (error: any) { setStatus(error.message); }
    finally { setBusy(false); }
  };

  const submitAnswer = async () => {
    if (!activeId || !answer.trim() || busy) return;
    const content = answer.trim();
    setActionError(""); setRetryLoadId(null); setBusy(true); setStatus("Interviewer is thinking…");
    try {
      const res = await api.answerSession(activeId, content);
      setMessages((current) => [...current, { role: "candidate", content }]);
      setAnswer("");
      if (res.message) setMessages((current) => [...current, { role: "interviewer", content: res.message.content }]);
      setStatus(res.status);
      if (res.score) { setScore(res.score); setScoreOpen(true); }
      if (res.status === "completed") await refreshSessions();
    } catch (error: any) {
      setActionError(`Could not send your answer: ${error.message || "Please try again."}`);
      setStatus("");
    }
    finally { setBusy(false); }
  };

  const endRound = async () => {
    if (!activeId) return;
    setBusy(true); setStatus("Scoring your interview…");
    try {
      const res = await api.endSession(activeId);
      setStatus("completed"); setScore(res.score); setScoreOpen(true); await refreshSessions();
    } catch (error: any) { setStatus(error.message); }
    finally { setBusy(false); }
  };

  const deleteSession = async (event: React.MouseEvent, session: SessionSummary) => {
    event.stopPropagation();
    if (!window.confirm("Delete this interview session and its conversation? This cannot be undone.")) return;
    try {
      await api.deleteSession(session.id);
      if (activeId === session.id) { setActiveId(null); setMessages([]); setScore(null); setStatus(""); setSetupOpen(true); }
      await refreshSessions();
    } catch (error: any) { setStatus(error.message); }
  };

  const onKeyDown = (event: React.KeyboardEvent) => {
    if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) { event.preventDefault(); submitAnswer(); }
  };

  const activeSession = sessions.find((item) => item.id === activeId);
  const canAnswer = Boolean(activeId && status !== "completed");

  return (
    <div className="interview-layout">
      {historyOpen && <aside className="session-sidebar">
        <div className="sidebar-heading"><span>Sessions</span><button onClick={() => setHistoryOpen(false)} aria-label="Collapse session history"><ChevronRight size={16} /></button></div>
        <button className="new-session-link" onClick={() => { setActiveId(null); setMessages([]); setScore(null); setStatus(""); setSetupOpen(true); }}><Plus size={15} /> New interview</button>
        {sessions.length === 0 ? <p className="history-empty">Your interviews will appear here.</p> : <ul className="session-list">
          {sessions.map((session) => <li key={session.id} className={`session-entry ${activeId === session.id ? "selected" : ""}`}>
            <button className="session-load" onClick={() => loadSession(session.id)} disabled={busy}>
              <span className="session-title">{ROUND_LABELS[session.round_type as keyof typeof ROUND_LABELS] || session.round_type}</span>
              <span className="session-meta"><span>{session.status}</span>{session.started_at && <><span>·</span><span>{new Date(session.started_at).toLocaleDateString()}</span></>}</span>
            </button>
            <button className="icon-button session-delete" title="Delete interview" aria-label="Delete interview" onClick={(event) => deleteSession(event, session)}><Trash2 size={14} /></button>
          </li>)}
        </ul>}
      </aside>}

      <section className="interview-main">
        {actionError && <div className="conversation-error" role="alert">
          <span>{actionError}</span>
          {retryLoadId !== null && <button type="button" onClick={() => loadSession(retryLoadId)} disabled={busy}>Retry</button>}
        </div>}
        <div className="interview-toolbar">
          {!historyOpen && <button className="icon-button history-expand" onClick={() => setHistoryOpen(true)} aria-label="Expand session history"><MessageSquare size={16} /></button>}
          <div className="toolbar-title"><span>{activeSession ? ROUND_LABELS[activeSession.round_type as keyof typeof ROUND_LABELS] || activeSession.round_type : "Interview practice"}</span>
            {activeSession && <span className={`status-pill ${status === "completed" ? "complete" : ""}`}>{status}</span>}
          </div>
          {canAnswer && <button className="quiet-button" onClick={endRound} disabled={busy}>End interview</button>}
        </div>

        <div className="setup-panel">
          <button className="setup-toggle" onClick={() => setSetupOpen(!setupOpen)} aria-expanded={setupOpen}>
            {setupOpen ? <ChevronDown size={16} /> : <ChevronRight size={16} />}
            <span>{setupOpen ? "Interview setup" : `${ROUND_LABELS[round as keyof typeof ROUND_LABELS]} · ${diff} · ${mode}`}</span>
            {!setupOpen && <span className="setup-summary">{resumeId ? "Resume added" : "No resume"} · {jdId ? "Job description added" : "No job description"}</span>}
          </button>
          {setupOpen && <div className="setup-fields">
            <label>Round<select value={round} onChange={(e) => setRound(e.target.value)} className="interview-select">{ROUNDS.map((item) => <option key={item} value={item}>{ROUND_LABELS[item]}</option>)}</select></label>
            <label>Difficulty<select value={diff} onChange={(e) => setDiff(e.target.value)} className="interview-select">{DIFFS.map((item) => <option key={item} value={item}>{item[0].toUpperCase() + item.slice(1)}</option>)}</select></label>
            <label>Mode<select value={mode} onChange={(e) => setMode(e.target.value as "text" | "voice")} className="interview-select"><option value="text">Text</option><option value="voice">Voice (soon)</option></select></label>
            <label>Resume<select value={resumeId} onChange={(e) => setResumeId(e.target.value ? Number(e.target.value) : "")} className="interview-select"><option value="">No resume</option>{resumes.map((resume) => <option key={resume.id} value={resume.id}>{resume.source_filename || `${resume.kind} resume #${resume.id}`}</option>)}</select></label>
            <label>Job description<select value={jdId} onChange={(e) => setJdId(e.target.value ? Number(e.target.value) : "")} className="interview-select"><option value="">No job description</option>{jds.map((jd) => <option key={jd.id} value={jd.id}>{jd.title || jd.company || `Job description #${jd.id}`}</option>)}</select></label>
            <button className="start-button" onClick={createAndStart} disabled={busy}><Plus size={15} /> New interview</button>
          </div>}
        </div>

        <div className="conversation-scroll">
          {messages.filter((message) => message.role !== "system").length === 0 ? <div className="conversation-empty">
            <div className="empty-icon"><MessageSquare size={21} /></div>
            <h2>Practice at your pace</h2>
            <p>Choose a round and start a conversation. Your interviewer will adapt as you answer.</p>
          </div> : <div className="conversation-column">
            {messages.filter((message) => message.role !== "system").map((message, index) => <article key={message.id || index} className={`message-row ${message.role === "candidate" ? "candidate" : "interviewer"}`}>
              <div className="message-content"><div className="message-speaker">{message.role === "candidate" ? "You" : "Interviewer"}</div><div className="message-text">{message.content}</div></div>
            </article>)}
            {busy && messages.length > 0 && <div className="thinking-indicator"><span /><span /><span /> Interviewer is thinking</div>}
            <div ref={chatEnd} />
          </div>}
          {score && <section className="score-panel">
            <button className="score-heading" onClick={() => setScoreOpen(!scoreOpen)} aria-expanded={scoreOpen}>
              <span>Your feedback</span><span className="score-total">{score.overall ?? "—"}<small> / 10</small></span><ChevronDown size={16} className={scoreOpen ? "" : "rotated"} />
            </button>
            {scoreOpen && <div className="score-content">
              {score.scores && <div className="score-dimensions">{Object.entries(score.scores).map(([key, value]) => <span key={key}>{key.replace(/_/g, " ")} <strong>{String(value)}</strong></span>)}</div>}
              {score.summary && <p>{score.summary}</p>}
              {score.improvements?.length > 0 && <ul>{score.improvements.map((item: string, index: number) => <li key={index}>{item}</li>)}</ul>}
            </div>}
          </section>}
        </div>

        {(canAnswer || (activeId && status === "completed")) && <div className="composer-wrap">
          {status && status !== "question" && status !== "follow_up" && status !== "completed" && !busy && <div className="conversation-status">{status}</div>}
          {canAnswer ? <div className="composer">
            <textarea ref={answerRef} value={answer} onChange={(e) => setAnswer(e.target.value)} onKeyDown={onKeyDown} rows={2} placeholder="Write your answer…" disabled={busy} aria-label="Your answer" />
            <div className="composer-footer"><span>Ctrl + Enter to send</span><div className="composer-actions"><button className="voice-button" type="button" disabled title="Voice input is coming soon" aria-label="Voice input is coming soon"><Mic size={17} /></button><button className="send-button" onClick={submitAnswer} disabled={busy || !answer.trim()} aria-label="Send answer" title="Send answer"><Send size={16} /></button></div></div>
          </div> : activeId && status === "completed" ? <div className="round-complete"><Clock3 size={16} /> Interview complete. Review your feedback above or start another round.</div> : null}
        </div>}
      </section>
    </div>
  );
}
