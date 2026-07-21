// frontend/src/components/LoadingState.tsx

interface Props {
  label?: string;
}

export default function LoadingState({ label = "Carregando dados..." }: Props) {
  return (
    <div className="flex min-h-48 items-center justify-center rounded-3xl border border-white/10 bg-white/[0.025]">
      <div className="flex items-center gap-3 text-globospot-muted">
        <div className="h-5 w-5 animate-spin rounded-full border-2 border-white/20 border-t-globospot-blue2" />
        <span className="text-sm font-medium">{label}</span>
      </div>
    </div>
  );
}