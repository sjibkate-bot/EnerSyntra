import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import "@fontsource-variable/schibsted-grotesk";
import "./styles.css";
import AppShell from "./components/AppShell";
import Dashboard from "./pages/Dashboard";
import Landing from "./pages/Landing";
import Login from "./pages/Login";
import { Energy, Finance, Planned, Projects } from "./pages/Modules";
import LeadCapture from "./pages/crm/LeadCapture";
import Leads from "./pages/crm/Leads";
import Pipeline from "./pages/crm/Pipeline";
import Segments from "./pages/crm/Segments";
import LeadDetail from "./pages/crm/LeadDetail";
import OpportunityDetail from "./pages/crm/OpportunityDetail";

const queryClient = new QueryClient({ defaultOptions: { queries: { staleTime: 30_000, retry: 1 } } });

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <Routes>
          <Route path="/" element={<Landing />} />
          <Route path="/login" element={<Login />} />
          <Route path="/app" element={<AppShell />}>
            <Route index element={<Dashboard />} />
            <Route path="crm" element={<Pipeline />} />
            <Route path="crm/leads" element={<Leads />} />
            <Route path="crm/leads/new" element={<LeadCapture />} />
            <Route path="crm/leads/:id" element={<LeadDetail />} />
            <Route path="crm/opportunities/:id" element={<OpportunityDetail />} />
            <Route path="crm/segments" element={<Segments />} />
            <Route path="projects" element={<Projects />} />
            <Route path="finance" element={<Finance />} />
            <Route path="energy" element={<Energy />} />
            <Route path="module/:slug" element={<Planned />} />
          </Route>
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
    </QueryClientProvider>
  </StrictMode>,
);
