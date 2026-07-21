import { Navigate, Route, Routes } from "react-router-dom";

import Sidebar from "./components/Sidebar";
import Topbar from "./components/Topbar";

import OverviewPage from "./pages/OverviewPage";
import PracasPage from "./pages/PracasPage";
import ProgramasPage from "./pages/ProgramasPage";
import DiarioPage from "./pages/DiarioPage";
import PracaCadernoPage from "./pages/PracaCadernoPage";
import ImportacaoPage from "./pages/ImportacaoPage";
import FaixasHorariasPage from "./pages/FaixasHorariasPage";

export default function App() {
  return (
    <div className="min-h-screen bg-globospot-bg text-globospot-text">
      <div className="flex min-h-screen">
        <Sidebar />

        <main className="flex min-w-0 flex-1 flex-col">
          <Topbar />

          <div className="flex-1 overflow-x-hidden px-6 pb-8 pt-5">
            <Routes>
              <Route path="/" element={<Navigate to="/overview" replace />} />
              <Route path="/overview" element={<OverviewPage />} />
              <Route path="/pracas" element={<PracasPage />} />
              <Route path="/programas" element={<ProgramasPage />} />
              <Route path="/diario" element={<DiarioPage />} />
              <Route path="/faixas-horarias" element={<FaixasHorariasPage />} />
              <Route
                path="/comparacao-praca-caderno"
                element={<PracaCadernoPage />}
              />
              <Route path="/importacao" element={<ImportacaoPage />} />
              <Route path="*" element={<Navigate to="/overview" replace />} />
            </Routes>
          </div>
        </main>
      </div>
    </div>
  );
}
