import { useCallback, useEffect, useRef, useState } from "react";
import {
  Alert,
  Box,
  Button,
  Card,
  CardContent,
  Divider,
  MenuItem,
  Stack,
  TextField,
  Typography,
} from "@mui/material";
import Editor from "@monaco-editor/react";
import type { OnMount } from "@monaco-editor/react";
import { health, reviewSnippet } from "../api/client";
import type { Lang, Mode, ReviewResp, Finding } from "../api/schema";
import FindingsList from "./FindingsList";

type EditorInstance = Parameters<OnMount>[0];
type MonacoInstance = Parameters<OnMount>[1];

const SEVERITY_MAP: Record<Finding["category"], number> = {
  bug: 8,    // monaco MarkerSeverity.Error
  style: 4,  // monaco MarkerSeverity.Warning
  clean: 2,  // monaco MarkerSeverity.Info
};

export default function CodeReviewForm() {
  const [lang, setLang] = useState<Lang>("python");
  const [code, setCode] = useState<string>("");
  const [loading, setLoading] = useState(false);
  const [resp, setResp] = useState<ReviewResp | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [models, setModels] = useState<string[] | null>(null);
  const [mode, setMode] = useState<Mode>("PRO");

  const editorRef = useRef<EditorInstance | null>(null);
  const monacoRef = useRef<MonacoInstance | null>(null);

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

  const onMount: OnMount = (editor, monaco) => {
    editorRef.current = editor;
    monacoRef.current = monaco;
  };

  const applyHighlights = useCallback((findings: Finding[]) => {
    const editor = editorRef.current;
    const monaco = monacoRef.current;
    if (!editor || !monaco) return;
    const model = editor.getModel();
    if (!model) return;

    // Clear old markers
    monaco.editor.setModelMarkers(model, "aireviewhub", []);
    if (!findings.length) return;

    const markers = findings.map((f) => ({
      startLineNumber: f.line_start,
      startColumn: 1,
      endLineNumber: f.line_end,
      endColumn: Number.MAX_SAFE_INTEGER,
      message: f.explanation,
      severity: SEVERITY_MAP[f.category] ?? 4,
    }));
    monaco.editor.setModelMarkers(model, "aireviewhub", markers);

    // Scroll to first finding
    editor.revealLineInCenter(findings[0].line_start);
  }, []);

  const onSubmit = async () => {
    if (!code.trim()) {
      setErr("Please enter some code before reviewing.");
      return;
    }
    setErr(null);
    setLoading(true);
    setResp(null);
    try {
      const r = await reviewSnippet({ lang, code, mode });
      setResp(r);
      applyHighlights(r.findings);
    } catch (e: unknown) {
      const msg = e instanceof Error ? e.message : "Request failed";
      setErr(msg);
      applyHighlights([]);
    } finally {
      setLoading(false);
    }
  };

  // Clear highlights when language changes
  const handleLangChange = (newLang: Lang) => {
    setLang(newLang);
    setResp(null);
    setErr(null);
    applyHighlights([]);
  };

  return (
    <Stack spacing={2}>
      {models !== null && !models.includes(lang) && (
        <Alert severity="warning">
          Model for <strong>{lang}</strong> is not loaded. Train it first or check the API health
          endpoint.
        </Alert>
      )}

      <Card
        variant="outlined"
        sx={{ borderRadius: 3, boxShadow: "0 10px 30px rgba(37, 99, 235, 0.08)" }}
      >
        <CardContent>
          <Stack spacing={2}>
            <Typography variant="h6" sx={{ fontWeight: 700 }}>
              Review a snippet
            </Typography>

            <Stack
              direction={{ xs: "column", sm: "row" }}
              spacing={2}
              alignItems="center"
            >
              <TextField
                select
                label="Language"
                size="small"
                value={lang}
                onChange={(e) => handleLangChange(e.target.value as Lang)}
                sx={{ width: 200 }}
                inputProps={{ "aria-label": "Select programming language" }}
              >
                <MenuItem value="python">Python</MenuItem>
                <MenuItem value="javascript">JavaScript</MenuItem>
              </TextField>

              <TextField
                select
                label="Detail"
                size="small"
                value={mode}
                onChange={(e) => setMode(e.target.value as Mode)}
                sx={{ width: 200 }}
                helperText={
                  mode === "BEGINNER"
                    ? "Plain-language, top 3 issues"
                    : "Full detail, with rule IDs"
                }
                inputProps={{ "aria-label": "Select review detail level" }}
              >
                <MenuItem value="BEGINNER">Beginner</MenuItem>
                <MenuItem value="PRO">Pro</MenuItem>
              </TextField>

              <Button
                onClick={onSubmit}
                variant="contained"
                disabled={loading || !code.trim()}
                sx={{ px: 3, height: 40 }}
                aria-label="Submit code for review"
              >
                {loading ? "Reviewing…" : "Review Code"}
              </Button>
            </Stack>

            <Box
              sx={{
                border: "1px solid",
                borderColor: "divider",
                borderRadius: 2,
                overflow: "hidden",
              }}
            >
              <Editor
                height="360px"
                language={lang === "python" ? "python" : "javascript"}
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
                  ariaLabel: "Code editor",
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
