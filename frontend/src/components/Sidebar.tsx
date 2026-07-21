// frontend/src/components/Sidebar.tsx

import { NavLink } from "react-router-dom";
import {
  Activity,
  BarChart3,
  CalendarDays,
  Clock3,
  Home,
  Layers3,
  MonitorUp,
  UploadCloud
} from "lucide-react";

const navItems = [
  {
    to: "/overview",
    label: "Visão geral",
    icon: Home
  },
  {
    to: "/pracas",
    label: "Praças",
    icon: MonitorUp
  },
  {
    to: "/programas",
    label: "Programas",
    icon: BarChart3
  },
  {
    to: "/diario",
    label: "Diário",
    icon: CalendarDays
  },
  {
    to: "/comparacao-praca-caderno",
    label: "Comparação Praça Caderno",
    icon: Activity
  },
  {
    to: "/faixas-horarias",
    label: "Faixas Horárias",
    icon: Clock3
  },
  {
    to: "/importacao",
    label: "Importação",
    icon: UploadCloud
  }
];

export default function Sidebar() {
  return (
    <aside className="sticky top-0 hidden h-screen w-72 shrink-0 border-r border-white/10 bg-globospot-bg2/80 px-4 py-5 shadow-soft backdrop-blur-xl lg:block">
      <div className="mb-8 flex items-center gap-3 px-2">
        <div className="flex h-11 w-11 items-center justify-center rounded-2xl bg-gradient-to-br from-globospot-blue to-globospot-blue2 shadow-card">
          <Layers3 className="h-5 w-5 text-white" />
        </div>

        <div>
          <div className="text-lg font-bold tracking-tight">GloboSpot</div>
          <div className="text-xs text-globospot-muted">Painel de performance</div>
        </div>
      </div>

      <nav className="space-y-1">
        {navItems.map((item) => {
          const Icon = item.icon;

          return (
            <NavLink
              key={item.to}
              to={item.to}
              className={({ isActive }) =>
                [
                  "flex items-center gap-3 rounded-2xl px-3 py-3 text-sm font-medium transition",
                  isActive
                    ? "bg-white/10 text-white shadow-card"
                    : "text-globospot-muted hover:bg-white/5 hover:text-white"
                ].join(" ")
              }
            >
              <Icon className="h-4 w-4 shrink-0" />
              <span className="leading-tight">{item.label}</span>
            </NavLink>
          );
        })}
      </nav>

      <div className="absolute bottom-5 left-4 right-4 rounded-3xl border border-white/10 bg-white/[0.03] p-4">
        <div className="text-xs font-semibold uppercase tracking-wide text-globospot-muted">
          Backend
        </div>
        <div className="mt-1 text-sm text-white">FastAPI ativo em localhost</div>
        <div className="mt-2 h-2 rounded-full bg-white/10">
          <div className="h-2 w-3/4 rounded-full bg-gradient-to-r from-globospot-blue to-globospot-green" />
        </div>
      </div>
    </aside>
  );
}
