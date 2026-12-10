import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { BrowserRouter, Route, Routes } from 'react-router';
import { WorkspaceRoute } from '../pages/workspace-route';
import { ThemeProvider } from '../shared/ui/theme-provider';

const queryClient = new QueryClient({
  defaultOptions: { queries: { retry: 1, staleTime: 1000 }, mutations: { retry: false } },
});
export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <ThemeProvider>
        <BrowserRouter>
          <Routes>
            <Route path="/" element={<WorkspaceRoute />} />
            <Route path="/chats" element={<WorkspaceRoute />} />
            <Route path="/chats/:chatId" element={<WorkspaceRoute />} />
            <Route path="/decisions" element={<WorkspaceRoute />} />
            <Route path="/decisions/:decisionId" element={<WorkspaceRoute />} />
            <Route path="/proposals" element={<WorkspaceRoute />} />
            <Route path="/proposals/:proposalId" element={<WorkspaceRoute />} />
            <Route path="/tasks/:taskId/proposals" element={<WorkspaceRoute />} />
            <Route path="/tasks/:taskId/proposals/:proposalId" element={<WorkspaceRoute />} />
            <Route path="/documents" element={<WorkspaceRoute />} />
            <Route path="/model" element={<WorkspaceRoute />} />
            <Route path="/requirements" element={<WorkspaceRoute />} />
            <Route path="/repository" element={<WorkspaceRoute />} />

            <Route path="/questions" element={<WorkspaceRoute />} />
            <Route path="/tasks/:taskId" element={<WorkspaceRoute />} />
            <Route path="/tasks/:taskId/chats" element={<WorkspaceRoute />} />
            <Route path="/tasks/:taskId/chats/:chatId" element={<WorkspaceRoute />} />
            <Route path="/tasks/:taskId/decisions" element={<WorkspaceRoute />} />
            <Route path="/tasks/:taskId/decisions/:decisionId" element={<WorkspaceRoute />} />
            <Route path="/tasks/:taskId/documents" element={<WorkspaceRoute />} />
            <Route path="/tasks/:taskId/model" element={<WorkspaceRoute />} />
            <Route path="/tasks/:taskId/requirements" element={<WorkspaceRoute />} />
            <Route path="/tasks/:taskId/repository" element={<WorkspaceRoute />} />

            <Route path="/tasks/:taskId/questions" element={<WorkspaceRoute />} />
          </Routes>
        </BrowserRouter>
      </ThemeProvider>
    </QueryClientProvider>
  );
}
