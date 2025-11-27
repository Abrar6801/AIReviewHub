import { Card, CardContent, Stack, Typography, Divider, Chip } from "@mui/material";
import type { Finding } from "../api/schema";
import SeverityChip from "./SeverityChip";

export default function FindingsList({ findings }: { findings: Finding[] }) {
  if (!findings?.length) return null;

  return (
    <Stack spacing={2}>
      {findings.map((f, idx) => (
        <Card key={idx} variant="outlined" sx={{ borderRadius: 3 }}>
          <CardContent>
            <Stack spacing={1}>
              <Stack direction="row" spacing={1} alignItems="center">
                <Chip
                  size="small"
                  label={f.category.toUpperCase()}
                  color={f.category === "bug" ? "error" : f.category === "style" ? "warning" : "success"}
                />
                <SeverityChip severity={f.severity} />
                <Typography variant="caption" sx={{ ml: 1, opacity: 0.7 }}>
                  {f.file_path} · L{f.line_start}–{f.line_end}
                </Typography>
              </Stack>
              <Divider />
              <Typography variant="body2" sx={{ whiteSpace: "pre-wrap" }}>
                {f.explanation}
              </Typography>
            </Stack>
          </CardContent>
        </Card>
      ))}
    </Stack>
  );
}

