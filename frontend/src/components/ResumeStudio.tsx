import { useState, useEffect, useRef } from "react";
import { api, ResumeSummary, JDSummary } from "../lib/api";
import { Trash2 } from "lucide-react";

export default function ResumeStudio() {
  const [resumes, setResumes] = useState<ResumeSummary[]>([]);
  const [jds, setJds] = useState<JDSummary[]>([]);
  const [selectedResume, setSelectedResume] = useState<number | null>(null);
  const [selectedJd, setSelectedJd] = useState<number | null>(null);
  const [resumeDetail, setResumeDetail] = useState<any>(null);
  const [match, setMatch] = useState<any>(null);
  const [tailored, setTailored] = useState<any>(null);
  const [prompt, setPrompt] = useState("");
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState("");
  const [jdText, setJdText] = useState("");
  const fileRef = useRef<HTMLInputElement>(null);

  const refresh = async () => {
    const [r, j] = await Promise.all([api.listResumes(), api.listJds()]);
    setResumes(r);
    setJds(j);
  };

  useEffect(() => {
    refresh().catch(console.error);
  }, []);

  useEffect(() => {
    if (selectedResume) {
      api.getResume(selectedResume).then(setResumeDetail).catch(console.error);
    } else {
      setResumeDetail(null);
    }
  }, [selectedResume]);

  const onUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setBusy(true);
    setStatus("Uploading & parsing…");
    try {
      const res = await api.uploadResume(file);
      await refresh();
      setSelectedResume(res.id);
      setStatus(
        res.canonical
          ? "Resume parsed"
          : "Resume saved, but structured parsing failed — check your LLM provider."
      );
    } catch (err: any) {
      setStatus(err.message);
    } finally {
      setBusy(false);
      if (fileRef.current) fileRef.current.value = "";
    }
  };

  const onCreateJd = async () => {
    if (!jdText.trim()) return;
    setBusy(true);
    setStatus("Parsing JD…");
    try {
      const res = await api.createJd(jdText);
      await refresh();
      setSelectedJd(res.id);
      setJdText("");
      setStatus(
        res.parsed
          ? "JD saved"
          : "JD saved, but parsing failed — check your LLM provider."
      );
    } catch (err: any) {
      setStatus(err.message);
    } finally {
      setBusy(false);
    }
  };

  const onMatch = async () => {
    if (!selectedResume || !selectedJd) return;
    setBusy(true);
    setStatus("Computing match…");
    try {
      const res = await api.match(selectedResume, selectedJd);
      setMatch(res.match);
      setStatus(`Match done (${res.latency_ms} ms)`);
    } catch (err: any) {
      setStatus(err.message);
    } finally {
      setBusy(false);
    }
  };

  const onTailor = async () => {
    if (!selectedResume || !selectedJd) return;
    setBusy(true);
    setStatus("Tailoring resume (draft + critique)…");
    try {
      const res = await api.tailor(selectedResume, selectedJd, prompt);
      setMatch(res.match);
      setTailored(res.tailored);
      await refresh();
      setSelectedResume(res.resume_id);
      setStatus(`Tailored (${res.latency_ms} ms)`);
    } catch (err: any) {
      setStatus(err.message);
    } finally {
      setBusy(false);
    }
  };

  const onDeleteResume = async (resume: ResumeSummary) => {
    const label = resume.source_filename || `Resume #${resume.id}`;
    if (!window.confirm(`Delete ${label} and any tailored versions? Interview links and saved tailoring results that use it will also be removed.`)) return;
    try {
      await api.deleteResume(resume.id);
      setSelectedResume(null); setResumeDetail(null); setTailored(null); setMatch(null);
      await refresh();
      setStatus("Resume deleted");
    } catch (error: any) { setStatus(error.message); }
  };

  const onDeleteJd = async (jd: JDSummary) => {
    const label = jd.title || jd.company || `Job description #${jd.id}`;
    if (!window.confirm(`Delete ${label}? Interview links and saved tailoring results that use it will also be removed.`)) return;
    try {
      await api.deleteJd(jd.id);
      setSelectedJd(null); setMatch(null); setTailored(null);
      await refresh();
      setStatus("Job description deleted");
    } catch (error: any) { setStatus(error.message); }
  };

  return (
    <div className="h-full flex">
      {/* Sidebar */}
      <aside className="w-56 border-r border-border p-3 flex flex-col gap-4 overflow-y-auto">
        <div>
          <div className="text-xs font-medium text-muted-foreground mb-2">Resumes</div>
          <ul className="space-y-1">
            {resumes.map((r) => (
              <li key={r.id} className="saved-item-row">
                <button
                  onClick={() => setSelectedResume(r.id)}
                  className={`w-full text-left text-sm px-2 py-1.5 rounded truncate ${
                    selectedResume === r.id ? "bg-accent" : "hover:bg-muted"
                  }`}
                >
                  <span className="text-muted-foreground text-xs mr-1">
                    {r.kind === "tailored" ? "t" : "b"}
                  </span>
                  {r.source_filename || `Resume #${r.id}`}
                </button>
                <button className="saved-item-delete" title="Delete resume" aria-label={`Delete ${r.source_filename || `resume ${r.id}`}`} onClick={() => onDeleteResume(r)}><Trash2 size={14} /></button>
              </li>
            ))}
          </ul>
          <input
            ref={fileRef}
            type="file"
            accept=".pdf,.docx,.txt"
            className="hidden"
            onChange={onUpload}
          />
          <button
            onClick={() => fileRef.current?.click()}
            disabled={busy}
            className="mt-2 w-full text-xs py-1.5 border border-border rounded hover:bg-muted"
          >
            Upload resume
          </button>
        </div>

        <div>
          <div className="text-xs font-medium text-muted-foreground mb-2">Job Descriptions</div>
          <ul className="space-y-1">
            {jds.map((j) => (
              <li key={j.id} className="saved-item-row">
                <button
                  onClick={() => setSelectedJd(j.id)}
                  className={`w-full text-left text-sm px-2 py-1.5 rounded truncate ${
                    selectedJd === j.id ? "bg-accent" : "hover:bg-muted"
                  }`}
                >
                  {j.title || j.company || `JD #${j.id}`}
                </button>
                <button className="saved-item-delete" title="Delete job description" aria-label={`Delete ${j.title || j.company || `job description ${j.id}`}`} onClick={() => onDeleteJd(j)}><Trash2 size={14} /></button>
              </li>
            ))}
          </ul>
        </div>
      </aside>

      {/* Main */}
      <div className="flex-1 flex flex-col overflow-hidden">
        <div className="p-4 border-b border-border flex flex-wrap gap-3 items-center">
          <button
            onClick={onMatch}
            disabled={busy || !selectedResume || !selectedJd}
            className="px-3 py-1.5 text-sm bg-primary text-primary-foreground rounded disabled:opacity-40"
          >
            Match
          </button>
          <button
            onClick={onTailor}
            disabled={busy || !selectedResume || !selectedJd}
            className="px-3 py-1.5 text-sm border border-border rounded disabled:opacity-40"
          >
            Tailor
          </button>
          <input
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            placeholder="Optional tailor prompt…"
            className="flex-1 min-w-[200px] bg-muted border border-border rounded px-3 py-1.5 text-sm outline-none focus:ring-1 focus:ring-primary"
          />
          {status && <span className="text-xs text-muted-foreground">{status}</span>}
        </div>

        {match && (
          <div className="px-4 py-2 border-b border-border bg-card text-sm flex flex-wrap gap-4">
            <span>
              Overall: <strong>{Math.round((match.overall || 0) * 100)}%</strong>
            </span>
            <span>
              Required coverage:{" "}
              <strong>{Math.round((match.required_skill_coverage || 0) * 100)}%</strong>
            </span>
            {match.missing_skills?.length > 0 && (
              <span className="text-amber-400">
                Missing: {match.missing_skills.slice(0, 6).join(", ")}
              </span>
            )}
          </div>
        )}

        <div className="flex-1 overflow-auto p-4 grid grid-cols-1 lg:grid-cols-2 gap-4">
          {/* Original / current */}
          <div className="space-y-2">
            <h3 className="text-sm font-medium text-muted-foreground">
              {selectedResume ? `Resume #${selectedResume}` : "Select a resume"}
            </h3>
            <pre className="text-xs bg-card border border-border rounded p-3 overflow-auto max-h-[60vh] whitespace-pre-wrap">
              {resumeDetail?.canonical
                ? JSON.stringify(resumeDetail.canonical, null, 2)
                : resumeDetail?.raw_text || "—"}
            </pre>
          </div>

          {/* Tailored or JD paste */}
          <div className="space-y-2">
            {tailored ? (
              <>
                <h3 className="text-sm font-medium text-muted-foreground">Tailored</h3>
                <pre className="text-xs bg-card border border-border rounded p-3 overflow-auto max-h-[60vh] whitespace-pre-wrap">
                  {JSON.stringify(tailored, null, 2)}
                </pre>
              </>
            ) : (
              <>
                <h3 className="text-sm font-medium text-muted-foreground">Paste JD</h3>
                <textarea
                  value={jdText}
                  onChange={(e) => setJdText(e.target.value)}
                  rows={12}
                  placeholder="Paste job description here…"
                  className="w-full bg-card border border-border rounded p-3 text-sm outline-none focus:ring-1 focus:ring-primary resize-y"
                />
                <button
                  onClick={onCreateJd}
                  disabled={busy || !jdText.trim()}
                  className="px-3 py-1.5 text-sm border border-border rounded disabled:opacity-40"
                >
                  Save JD
                </button>
              </>
            )}
          </div>
        </div>

        {match?.recommended_edits?.length > 0 && (
          <div className="px-4 py-3 border-t border-border text-sm">
            <div className="text-muted-foreground mb-1">Suggested edits</div>
            <ul className="list-disc list-inside space-y-1">
              {match.recommended_edits.map((e: string, i: number) => (
                <li key={i}>{e}</li>
              ))}
            </ul>
          </div>
        )}
      </div>
    </div>
  );
}
