import { useEffect, useState } from "react";
import { Archive, ChevronDown, RotateCcw } from "lucide-react";
import toast from "react-hot-toast";
import { roomService } from "../services/api";
import { translateMessage } from "../utils/translations";

const TYPE_LABELS = { AULA: "Aula", LABORATÓRIO: "Laboratório", REUNIÃO: "Reunião", AUDITÓRIO: "Auditório" };

/**
 * Salas desativadas (só para o admin), com o botão para as reativar.
 * A lista só é pedida com a secção aberta, e volta a ser pedida quando as salas ativas mudam
 * (por exemplo, quando se desativa uma).
 */
export default function InactiveRooms({ activeIds, onReactivated }) {
    const [open, setOpen] = useState(false);
    const [rooms, setRooms] = useState(null); // null: ainda a carregar
    const [busyId, setBusyId] = useState(null);

    useEffect(() => {
        if (!open) return;
        let ignore = false; // uma resposta atrasada não substitui uma mais recente
        roomService.getInactive()
            .then((data) => !ignore && setRooms(Array.isArray(data) ? data : []))
            .catch(() => !ignore && setRooms([]));
        return () => { ignore = true; };
    }, [open, activeIds]);

    const reactivate = async (room) => {
        setBusyId(room.id);
        try {
            await roomService.reactivate(room.id);
            setRooms((prev) => prev.filter((r) => r.id !== room.id));
            toast.success(`Sala "${room.name}" reativada.`);
            onReactivated?.();
        } catch (err) {
            toast.error(translateMessage(err.message) || "Erro ao reativar a sala.");
        } finally {
            setBusyId(null);
        }
    };

    return (
        <section className="mt-8">
            <button
                onClick={() => setOpen((o) => !o)}
                aria-expanded={open}
                className="flex items-center gap-2 text-sm font-semibold text-gray-600 dark:text-slate-300 hover:text-gray-900 dark:hover:text-white transition-colors"
            >
                <Archive size={15} />
                Salas desativadas
                <ChevronDown size={14} className={`transition-transform ${open ? "rotate-180" : ""}`} />
            </button>

            {open && (
                <div className="mt-3 bg-white dark:bg-slate-800 rounded-xl border border-gray-100 dark:border-slate-700 shadow-sm divide-y divide-gray-100 dark:divide-slate-700">
                    {rooms === null ? (
                        <p className="px-4 py-3 text-sm text-gray-400 dark:text-slate-500">A carregar...</p>
                    ) : rooms.length === 0 ? (
                        <p className="px-4 py-3 text-sm text-gray-400 dark:text-slate-500">Não há salas desativadas.</p>
                    ) : (
                        rooms.map((room) => (
                            <div key={room.id} className="flex items-center justify-between gap-3 px-4 py-3">
                                <div className="min-w-0">
                                    <p className="text-sm font-medium text-gray-700 dark:text-slate-200 truncate">{room.name}</p>
                                    <p className="text-xs text-gray-400 dark:text-slate-500">
                                        {TYPE_LABELS[room.type] ?? room.type} · {room.capacity} lugares
                                        {room.has_projector ? " · projetor" : ""}
                                    </p>
                                </div>
                                <button
                                    onClick={() => reactivate(room)}
                                    disabled={busyId === room.id}
                                    className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold text-emerald-700 dark:text-emerald-400 bg-emerald-50 dark:bg-emerald-900/30 hover:bg-emerald-100 dark:hover:bg-emerald-900/50 disabled:opacity-60 transition-colors shrink-0"
                                >
                                    <RotateCcw size={12} />
                                    {busyId === room.id ? "A reativar..." : "Reativar"}
                                </button>
                            </div>
                        ))
                    )}
                </div>
            )}
        </section>
    );
}
