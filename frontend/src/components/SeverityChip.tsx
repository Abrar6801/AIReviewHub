import { Chip } from "@mui/material";

export default function SeverityChip({ severity }: { severity: "LOW" | "MED" | "HIGH" }) {
  const color =
    severity === "HIGH" ? "error" : severity === "MED" ? "warning" : "default";
  return <Chip size="small" label={severity} color={color as any} variant="outlined" />;
}
