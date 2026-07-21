// frontend/src/components/Topbar.tsx

import { Activity, Server } from "lucide-react";
import { useEffect, useState } from "react";

import { getHealth } from "../services/api";
import type { HealthResponse } from "../types/globospot";

export default function Topbar() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [erro, setErro] = useState<string | null>(null);

  useEffect(() => {
    let mounted = true;

    getHealth()
      .then((data) => {
        if (mounted) {
          setHealth(data);
          setErro(null);
        }
      })
      .catch((error: unknown) => {
        if (mounted) {
          setErro(error instanceof Error ? error.message : "Erro ao conectar com API");
        }
      });

    return () => {
      mounted = false;
    };
  }, []);

  return (
    <header className="sticky top-0 z-20 border-b border-white/10 bg-globospot-bg/85 px-6 py-4 backdrop-blur-xl">
      <div className="flex items-center justify-between gap-4">
        <div>
          <div className="text-xs font-semibold uppercase tracking-[0.18em] text-globospot-blue2">
            Painel GloboSpot
          </div>

          <h1 className="mt-1 text-2xl font-bold tracking-tight">
            Audiência, programação e evolução por praça
          </h1>
        </div>

        <div className="hidden items-center gap-3 md:flex">
          <div className="rounded-2xl border border-white/10 bg-white/[0.03] px-4 py-2">
            <div className="flex items-center gap-2 text-xs text-globospot-muted">
              <Server className="h-3.5 w-3.5" />
              API
            </div>

            <div className="mt-1 text-sm font-semibold">
              {health
                ? `${health.app_name} ${health.version}`
                : erro
                  ? "Offline"
                  : "Conectando..."}
            </div>
          </div>

          <div className="rounded-2xl border border-white/10 bg-white/[0.03] px-4 py-2">
            <div className="flex items-center gap-2 text-xs text-globospot-muted">
              <Activity className="h-3.5 w-3.5" />
              Status
            </div>

            <div
              className={[
                "mt-1 text-sm font-semibold",
                health
                  ? "text-globospot-green"
                  : erro
                    ? "text-globospot-red"
                    : "text-globospot-amber"
              ].join(" ")}
            >
              {health ? "Online" : erro ? "Erro" : "Verificando"}
            </div>
          </div>
        </div>
      </div>
    </header>
  );
}