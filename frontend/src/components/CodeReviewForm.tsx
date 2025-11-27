import { useEffect, useMemo, useRef, useState } from "react";
import { Box, Button, Card, CardContent, Divider, MenuItem, Stack, TextField, Typography, Alert } from "@mui/material";
import Editor from "@monaco-editor/react";
import { health, reviewSnippet } from "../api/client";
import type { Lang, ReviewResp, Finding } from "../api/schema";
import FindingsList from "./FindingsList";

const SAMPLE_PY = `def f(n):
    total = 0
    for i in range(n):
        if i >= n:  # suspicious boundary
            return i
        total += i
    return total
`;

const SAMPLE_JS = `function sum(n){
  let total = 0;
  for(let i=0;i<=n;i++){ // suspicious boundary & loose eq
    if(i==n) return i;
    total += i;
  }
  return total;
}
`;

// crude line guesser for demo: look for common patterns
function guessLineNumbers(code: string, lang: Lang): [number, number] {
  const lines = code.split("\n");
  const patterns = lang === "javascript"
    ? [/===?/, /<=\s*n\b/, /\bif\s*\(.*==.*\)/]
    : [/>=\s*n\b/, /\brange\s*\(.*\)/, /\bif\b.*>=/];
  for (let p of patterns) {
    for (let i = 0; i < lines.length; i++) {
      if (p.test(lines[i])) return [i + 1, i + 1];
    }
  }
  return [1, Math.max(1, lines.length)];
}

export default function CodeReviewForm() {
  const [lang, setLang] = useState<Lang>("python");
  const [code, setCode] = useState<string>(SAMPLE_PY);
  const [loading, setLoading] = useState(false);
  const [resp, setResp] = useState<ReviewResp | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [models, setModels] = useState<string[] | null>(null);

  // Monaco decorations
  const editorRef = useRef<any>(null);
  const monacoRef = useRef<any>(null);

  useEffect(() => {
    health()
      .then((h) => {
        const m =
          (h.baseline_loaded as string[] | undefined) ??
          (h.transformer_loaded as string[] | undefined) ??
          (h.loaded_models as string[] | undefined) ??
          [];
        setModels(m);
      })
      .catch(() => setModels([]));
  }, []);

  // swap sample on language change if user didn't edit
  const isDefault = useMemo(() => code === SAMPLE_PY || code === SAMPLE_JS, [code]);
  useEffect(() => {
    if (isDefault) setCode(lang === "python" ? SAMPLE_PY : SAMPLE_JS);
  }, [lang]);

  const onMount = (editor: any, monaco: any) => {
    editorRef.current = editor;
    monacoRef.current = monaco;
  };

  const applyHighlights = (f: Finding | undefined) => {
    if (!editorRef.current || !monacoRef.current) return;
    const editor = editorRef.current;
    const monaco = monacoRef.current;
    const model = editor.getModel();
    if (!model) return;

    // clear old markers
    monaco.editor.setModelMarkers(model, "owner", []);

    if (!f) return;
    const [start, end] = guessLineNumbers(model.getValue(), lang);
    monaco.editor.setModelMarkers(model, "owner", [{
      startLineNumber: start,
      startColumn: 1,
      endLineNumber: end,
      endColumn: 1e6,
      message: f.explanation,
      severity: monaco.MarkerSeverity.Warning
    }]);
  };

  const onSubmit = async () => {
    setErr(null); setLoading(true); setResp(null);
    try {
      const r = await reviewSnippet({ lang, code, mode: "BEGINNER" });
      setResp(r);
      applyHighlights(r.findings[0]); // highlight first finding
    } catch (e: any) {
      setErr(e?.message || "Request failed");
    } finally { setLoading(false); }
  };

  const editorLang = lang === "python" ? "python" : "javascript";

  return (
    <Stack spacing={2}>
      {models && !models.includes(lang) && (
        <Alert severity="warning">
          Model for <strong>{lang}</strong> not loaded. Train it or check the API health.
        </Alert>
      )}

      <Card variant="outlined" sx={{ borderRadius: 3, boxShadow: "0 10px 30px rgba(37, 99, 235, 0.08)" }}>
        <CardContent>
          <Stack spacing={2}>
            <Typography variant="h6" sx={{ fontWeight: 700 }}>Review a snippet</Typography>

            <Stack direction={{ xs: "column", sm: "row" }} spacing={2} alignItems="center">
              <TextField
                select
                label="Language"
                size="small"
                value={lang}
                onChange={(e) => setLang(e.target.value as Lang)}
                sx={{ width: 200 }}
              >
                <MenuItem value="python">Python</MenuItem>
                <MenuItem value="javascript">JavaScript</MenuItem>
              </TextField>

              <Button onClick={onSubmit} variant="contained" disabled={loading} sx={{ px: 3, height: 40 }}>
                {loading ? "Reviewing…" : "Review Code"}
              </Button>
            </Stack>

            <Box sx={{ border: "1px solid", borderColor: "divider", borderRadius: 2, overflow: "hidden" }}>
              <Editor
                height="360px"
                language={editorLang}
                value={code}
                onChange={(v) => setCode(v ?? "")}
                onMount={onMount}
                options={{
                  fontSize: 14,
                  minimap: { enabled: false },
                  wordWrap: "on",
                  scrollBeyondLastLine: false,
                  automaticLayout: true,
                  tabSize: 2,
                }}
              />
            </Box>

            {err && <Alert severity="error">{err}</Alert>}

            {resp && (
              <>
                <Divider />
                <Typography variant="subtitle1" sx={{ opacity: 0.7, fontWeight: 600 }}>
                  Findings · {resp.findings.length} · {resp.latency_ms} ms
                </Typography>
                <FindingsList findings={resp.findings} />
              </>
            )}
          </Stack>
        </CardContent>
      </Card>
    </Stack>
  );
}

