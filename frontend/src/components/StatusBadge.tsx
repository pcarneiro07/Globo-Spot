// frontend/src/components/StatusBadge.tsx

interface Props {
  ok: boolean;
  label?: string;
}

export default function StatusBadge({ ok, label }: Props) {
  return (
    <span
      className={[
        "inline-flex items-center gap-2 rounded-full px-3 py-1 text-xs font-bold",
        ok ? "bg-globospot-green/15 text-globospot-green" : "bg-globospot-red/15 text-globospot-red"
      ].join(" ")}
    >
      <span className={["h-2 w-2 rounded-full", ok ? "bg-globospot-green" : "bg-globospot-red"].join(" ")} />
      {label || (ok ? "OK" : "Erro")}
    </span>
  );
}