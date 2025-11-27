import { Container, CssBaseline, ThemeProvider, createTheme, Box, Stack, Typography, Paper } from "@mui/material";
import CodeReviewForm from "./components/CodeReviewForm";

const theme = createTheme({
  palette: {
    mode: "light",
    primary: { main: "#2563eb" },
    secondary: { main: "#0ea5e9" },
    background: { default: "transparent" },
  },
  shape: { borderRadius: 14 },
  typography: {
    h3: { fontWeight: 700, letterSpacing: -0.5 },
    h6: { fontWeight: 600 },
  },
});

export default function App() {
  return (
    <ThemeProvider theme={theme}>
      <CssBaseline />
      <Container maxWidth="lg" sx={{ py: 4 }}>
        <Stack spacing={3}>
          <Paper elevation={0} sx={{ p: 3, background: "rgba(255,255,255,0.8)", backdropFilter: "blur(6px)" }}>
            <Stack spacing={1}>
              <Typography variant="h3">AIReviewHub</Typography>
              <Typography variant="h6" color="text.secondary">
                Local, AI-assisted reviews for Python & JavaScript — fast feedback with explainable findings.
              </Typography>
            </Stack>
          </Paper>

          <Box sx={{ display: "grid", gap: 3, gridTemplateColumns: { xs: "1fr", md: "1fr" } }}>
            <CodeReviewForm />
          </Box>
        </Stack>
      </Container>
    </ThemeProvider>
  );
}
