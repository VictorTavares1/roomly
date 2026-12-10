import { useEffect, useState, useCallback, useRef } from "react";
import { Trash2, Calendar, Clock, MapPin, Search, ShieldCheck, Filter, ChevronDown, Pencil, Save, X, AlignLeft } from "lucide-react";
import Pagination from "../components/Pagination";
import toast from "react-hot-toast";
import Layout from "../components/Layout";
import { reservationService, roomService } from "../services/api";
import { useSSE } from "../hooks/useSSE";
import { translateMessage } from "../utils/translations";
import TimeSelect from "../components/TimeSelect";
import DateSelect from "../components/DateSelect";
import { useAuth } from "../context/AuthContext";

export default function ManageReservations() {
    const { user } = useAuth();
    const isAdmin = user?.role === "admin";
    const [reservations, setReservations] = useState([]);
    const [searchTerm, setSearchTerm] = useState("");
    const [filter, setFilter] = useState("todos");
    const [filterOpen, setFilterOpen] = useState(false);
    const [page, setPage] = useState(1);
    const PER_PAGE = 10;
    const filterRef = useRef(null);

    const FILTERS = [
        { key: "todos",    label: "Todos"    },
        { key: "futuras",  label: "Futuras"  },
        { key: "passadas", label: "Passadas" },
    ];

    useEffect(() => {
        const handler = (e) => { if (filterRef.current && !filterRef.current.contains(e.target)) setFilterOpen(false); };
        document.addEventListener("mousedown", handler);
        return () => document.removeEventListener("mousedown", handler);
    }, []);

    const fetchReservations = useCallback(() => {
        reservationService.getAll()
            .then((data) => setReservations(data))
            .catch((err) => console.error("Erro:", err));
    }, []);

    useEffect(() => {
        fetchReservations();
        const interval = setInterval(fetchReservations, 10000);
        return () => clearInterval(interval);
    }, [fetchReservations]);

    useSSE(["reservations"], fetchReservations);

    const handleDelete = async (id) => {
        toast((t) => (
            <div className="flex flex-col gap-2">
                <p className="font-medium">Atenção Admin: Vais cancelar a reserva de outra pessoa. Confirmas?</p>
                <div className="flex gap-2">
                    <button onClick={async () => {
                        toast.dismiss(t.id);
                        try {
                            const res = await reservationService.cancel(id);
                            if (res.status === "sucesso") {
                                setReservations((prev) => prev.filter((r) => r.id !== id));
                                toast.success("Reserva cancelada com sucesso!");
                            } else {
                                toast.error(translateMessage(res.mensagem));
                            }
                        } catch (error) {
                            console.error("Erro:", error);
                            toast.error(translateMessage(error.message) || "Erro ao cancelar reserva.");
                        }
                    }} className="px-3 py-1 bg-red-600 text-white rounded-lg text-sm font-bold hover:bg-red-700">Sim, cancelar</button>
                    <button onClick={() => toast.dismiss(t.id)} className="px-3 py-1 bg-gray-200 text-gray-700 rounded-lg text-sm font-bold hover:bg-gray-300">Não</button>
                </div>
            </div>
        ), { duration: 10000 });
    };

    // Modal de edição
    const [editModal, setEditModal] = useState(null);
    const [editForm, setEditForm] = useState({ roomId: "", date: "", startTime: "", endTime: "", purpose: "" });
    const [editRooms, setEditRooms] = useState([]);
    const [editLoading, setEditLoading] = useState(false);

    const openEdit = (reserva) => {
        const start = new Date(reserva.start_time);
        const end = new Date(reserva.end_time);
        setEditForm({
            roomId: String(reserva.rooms_id || reserva.room_id || ""),
            date: start.toISOString().slice(0, 10),
            startTime: start.toTimeString().slice(0, 5),
            endTime: end.toTimeString().slice(0, 5),
            purpose: reserva.purpose || "",
        });
        setEditModal(reserva);
        if (editRooms.length === 0) roomService.getAll().then(setEditRooms).catch(() => {});
    };

    const handleEditSubmit = async (e) => {
        e.preventDefault();
        if (editForm.startTime >= editForm.endTime) {
            toast.error("A hora de fim tem de ser depois do início.");
            return;
        }
        const [sh, sm] = editForm.startTime.split(":").map(Number);
        const [eh, em] = editForm.endTime.split(":").map(Number);
        if ((eh * 60 + em) - (sh * 60 + sm) < 15) {
            toast.error("A reserva deve ter pelo menos 15 minutos de duração.");
            return;
        }
        if (editForm.purpose.trim().length < 3) {
            toast.error("O motivo deve ter pelo menos 3 caracteres.");
            return;
        }
        if (editForm.purpose.trim().length > 200) {
            toast.error("O motivo não pode ter mais de 200 caracteres.");
            return;
        }
        setEditLoading(true);
        try {
            const res = await reservationService.update({
                id: editModal.id,
                rooms_id: editForm.roomId,
                start_time: `${editForm.date} ${editForm.startTime}:00`,
                end_time: `${editForm.date} ${editForm.endTime}:00`,
                purpose: editForm.purpose,
            });
            if (res.status === "sucesso") {
                toast.success("Reserva atualizada com sucesso!");
                fetchReservations();
                setEditModal(null);
            } else {
                toast.error(translateMessage(res.mensagem) || "Erro ao atualizar reserva.");
            }
        } catch (err) {
            toast.error(translateMessage(err.message) || "Erro ao atualizar reserva.");
        } finally {
            setEditLoading(false);
        }
    };

    const now = new Date();
    const filteredReservations = reservations.filter((reserva) => {
        const term = searchTerm.toLowerCase();
        const matchSearch =
            reserva.user_name.toLowerCase().includes(term) ||
            reserva.room_name.toLowerCase().includes(term) ||
            reserva.purpose.toLowerCase().includes(term) ||
            reserva.start_time.includes(term);
        const start = new Date(reserva.start_time);
        const matchFilter =
            filter === "todos" ? true :
            filter === "futuras" ? start >= now :
            start < now;
        return matchSearch && matchFilter;
    });
    const totalPages = Math.ceil(filteredReservations.length / PER_PAGE);
    const pagedReservations = filteredReservations.slice((page - 1) * PER_PAGE, page * PER_PAGE);

    const canAct = (reserva) => new Date(reserva.end_time) > new Date() && reserva.status !== 'cancelada';

    return (
        <Layout>
            <div className="mb-7">
                <h1 className="text-2xl font-bold text-gray-800 dark:text-slate-100 flex items-center gap-2.5">
                    <ShieldCheck size={22} className="text-blue-500" />
                    Gerir Reservas
                </h1>
                <p className="text-sm text-gray-400 dark:text-slate-500 mt-1">
                    Consulta, edita e cancela reservas de todos os utilizadores.
                </p>
            </div>

            <div className="flex gap-3 mb-5">
                <div className="relative flex-1">
                    <Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-gray-400 pointer-events-none" />
                    <input
                        type="text"
                        value={searchTerm}
                        onChange={e => { setSearchTerm(e.target.value); setPage(1); }}
                        placeholder="Pesquisar por nome, sala, motivo..."
                        className="w-full pl-9 pr-4 py-2.5 bg-white dark:bg-slate-800 border border-gray-200 dark:border-slate-700 rounded-xl text-sm text-slate-700 dark:text-slate-200 outline-none focus:ring-2 focus:ring-blue-500/30 focus:border-blue-500 transition-all"
                    />
                </div>

                <div ref={filterRef} className="relative shrink-0">
                    <button
                        onClick={() => setFilterOpen(v => !v)}
                        className="cursor-pointer relative flex items-center gap-2 px-4 py-2.5 rounded-xl text-sm font-semibold border bg-white dark:bg-slate-800 text-gray-600 dark:text-slate-300 border-gray-200 dark:border-slate-600 hover:border-gray-300 dark:hover:border-slate-500 transition-all duration-150"
                    >
                        <Filter size={14} />
                        Filtro
                        <ChevronDown size={13} className={`transition-transform duration-150 ${filterOpen ? "rotate-180" : ""}`} />
                        {filter !== "todos" && (
                            <span className="absolute -top-1 -right-1 w-2.5 h-2.5 rounded-full bg-blue-500 border-2 border-white dark:border-slate-800" />
                        )}
                    </button>

                    {filterOpen && (
                        <div className="absolute right-0 mt-1.5 w-40 bg-white dark:bg-slate-800 border border-gray-200 dark:border-slate-600 rounded-xl shadow-lg overflow-hidden z-20">
                            {FILTERS.map(f => (
                                <button
                                    key={f.key}
                                    onClick={() => { setFilter(f.key); setPage(1); setFilterOpen(false); }}
                                    className={`cursor-pointer w-full text-left px-4 py-2.5 text-sm transition-colors duration-100 ${
                                        filter === f.key
                                            ? "bg-gray-50 dark:bg-slate-700/50 text-gray-800 dark:text-slate-100 font-semibold"
                                            : "text-gray-700 dark:text-slate-200 hover:bg-gray-50 dark:hover:bg-slate-700/50"
                                    }`}
                                >
                                    {f.label}
                                </button>
                            ))}
                        </div>
                    )}
                </div>
            </div>

            {/* Mobile cards */}
            <div className="lg:hidden flex flex-col gap-3">
                {filteredReservations.length === 0 ? (
                    <div className="p-12 text-center text-gray-400 dark:text-slate-500 flex flex-col items-center gap-4 bg-white dark:bg-slate-800 rounded-2xl border border-gray-100 dark:border-slate-700">
                        <Search size={48} className="opacity-20" />
                        <p>Nenhuma reserva encontrada.</p>
                    </div>
                ) : pagedReservations.map((reserva) => (
                    <div key={reserva.id} className="bg-white dark:bg-slate-800 rounded-xl border border-gray-100 dark:border-slate-700 p-4 flex flex-col gap-2">
                        <div className="flex items-center justify-between">
                            <div className="flex items-center gap-2">
                                <div className="w-8 h-8 rounded-full bg-blue-100 dark:bg-blue-900/30 text-blue-600 dark:text-blue-400 flex items-center justify-center text-xs font-bold">
                                    {reserva.user_name.charAt(0).toUpperCase()}
                                </div>
                                <span className="font-semibold text-sm text-slate-700 dark:text-slate-300">{reserva.user_name}</span>
                            </div>
                            {isAdmin && canAct(reserva) && (
                                <div className="flex items-center gap-1">
                                    <button onClick={() => openEdit(reserva)} title="Editar reserva"
                                        className="cursor-pointer p-2 rounded-lg text-blue-400 hover:bg-blue-50 dark:hover:bg-blue-900/20 transition-colors">
                                        <Pencil size={14} />
                                    </button>
                                    <button onClick={() => handleDelete(reserva.id)} title="Cancelar reserva"
                                        className="cursor-pointer p-2 rounded-lg text-red-400 hover:bg-red-50 dark:hover:bg-red-900/20 transition-colors">
                                        <Trash2 size={14} />
                                    </button>
                                </div>
                            )}
                        </div>
                        <div className="flex items-center gap-1 text-sm text-slate-600 dark:text-slate-400">
                            <MapPin size={13} className="text-gray-400 shrink-0" /> {reserva.room_name}
                        </div>
                        <div className="flex items-center gap-2 text-xs">
                            <span className="font-bold text-gray-700 dark:text-slate-300">{new Date(reserva.start_time).toLocaleDateString('pt-PT')}</span>
                            <span className="text-blue-600 dark:text-blue-400 bg-blue-50 dark:bg-blue-900/30 px-2 py-0.5 rounded flex items-center gap-1">
                                <Clock size={10} />
                                {new Date(reserva.start_time).toLocaleTimeString('pt-PT', { hour: '2-digit', minute: '2-digit' })} - {new Date(reserva.end_time).toLocaleTimeString('pt-PT', { hour: '2-digit', minute: '2-digit' })}
                            </span>
                        </div>
                        <p className="text-xs text-gray-400 dark:text-slate-500">"{reserva.purpose}"</p>
                    </div>
                ))}
            </div>

            {/* Desktop table */}
            <div className="hidden lg:block bg-white dark:bg-slate-800 rounded-2xl border border-gray-100 dark:border-slate-700 overflow-hidden overflow-x-auto">
                {filteredReservations.length === 0 ? (
                    <div className="p-12 text-center text-gray-400 dark:text-slate-500 flex flex-col items-center gap-4">
                        <Search size={48} className="opacity-20" />
                        <p>Nenhuma reserva encontrada.</p>
                    </div>
                ) : (
                    <table className="w-full text-left">
                        <thead className="bg-gray-50 dark:bg-slate-900/50 border-b border-gray-100 dark:border-slate-700">
                            <tr>
                                <th className="px-5 py-3.5 text-xs font-bold text-gray-400 dark:text-slate-500 uppercase tracking-wider">Utilizador</th>
                                <th className="px-5 py-3.5 text-xs font-bold text-gray-400 dark:text-slate-500 uppercase tracking-wider">Sala</th>
                                <th className="px-5 py-3.5 text-xs font-bold text-gray-400 dark:text-slate-500 uppercase tracking-wider">Data / Hora</th>
                                <th className="px-5 py-3.5 text-xs font-bold text-gray-400 dark:text-slate-500 uppercase tracking-wider">Motivo</th>
                                {isAdmin && <th className="px-5 py-3.5 text-xs font-bold text-gray-400 dark:text-slate-500 uppercase tracking-wider text-right">Ação</th>}
                            </tr>
                        </thead>
                        <tbody className="divide-y divide-gray-50 dark:divide-slate-700/60">
                            {pagedReservations.map((reserva) => (
                                <tr key={reserva.id} className="hover:bg-gray-50 dark:hover:bg-slate-700/30 transition-colors">
                                    <td className="px-5 py-4 font-medium text-slate-700 dark:text-slate-300">
                                        <div className="flex items-center gap-2">
                                            <div className="w-8 h-8 rounded-full bg-blue-100 dark:bg-blue-900/30 text-blue-600 dark:text-blue-400 flex items-center justify-center text-xs font-bold shrink-0">
                                                {reserva.user_name.charAt(0).toUpperCase()}
                                            </div>
                                            {reserva.user_name}
                                        </div>
                                    </td>
                                    <td className="px-5 py-4 text-sm text-slate-600 dark:text-slate-400">
                                        <span className="flex items-center gap-1">
                                            <MapPin size={13} className="text-gray-400 shrink-0" /> {reserva.room_name}
                                        </span>
                                    </td>
                                    <td className="px-5 py-4">
                                        <div className="flex flex-col text-sm">
                                            <span className="font-bold text-gray-700 dark:text-slate-300">{new Date(reserva.start_time).toLocaleDateString('pt-PT')}</span>
                                            <span className="text-xs text-blue-600 dark:text-blue-400 bg-blue-50 dark:bg-blue-900/30 px-2 py-0.5 rounded w-fit flex items-center gap-1 mt-1">
                                                <Clock size={10} />
                                                {new Date(reserva.start_time).toLocaleTimeString('pt-PT', { hour: '2-digit', minute: '2-digit' })} - {new Date(reserva.end_time).toLocaleTimeString('pt-PT', { hour: '2-digit', minute: '2-digit' })}
                                            </span>
                                        </div>
                                    </td>
                                    <td className="px-5 py-4 text-gray-500 dark:text-slate-400 text-sm">"{reserva.purpose}"</td>
                                    {isAdmin && (
                                        <td className="px-5 py-4">
                                            <div className="flex justify-end gap-1">
                                                {canAct(reserva) && (
                                                    <>
                                                        <button onClick={() => openEdit(reserva)} title="Editar reserva"
                                                            className="cursor-pointer p-2 rounded-lg text-blue-400 hover:bg-blue-50 dark:hover:bg-blue-900/20 transition-colors">
                                                            <Pencil size={15} />
                                                        </button>
                                                        <button onClick={() => handleDelete(reserva.id)} title="Cancelar reserva"
                                                            className="cursor-pointer p-2 rounded-lg text-red-400 hover:bg-red-50 dark:hover:bg-red-900/20 transition-colors">
                                                            <Trash2 size={15} />
                                                        </button>
                                                    </>
                                                )}
                                            </div>
                                        </td>
                                    )}
                                </tr>
                            ))}
                        </tbody>
                    </table>
                )}
                <Pagination page={page} totalPages={totalPages} onChange={setPage} />
            </div>

            {/* Modal de Edição */}
            {editModal && (
                <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/50 backdrop-blur-sm" onClick={() => setEditModal(null)}>
                    <div className="bg-white dark:bg-slate-800 rounded-2xl shadow-2xl w-full max-w-md" onClick={e => e.stopPropagation()}>
                        <div className="flex items-center justify-between px-6 py-4 border-b border-gray-100 dark:border-slate-700">
                            <div>
                                <p className="font-bold text-gray-800 dark:text-slate-100 flex items-center gap-2">
                                    <Pencil size={15} className="text-blue-500" /> Editar Reserva
                                </p>
                                <p className="text-xs text-gray-400 dark:text-slate-500 mt-0.5">{editModal.user_name} · {editModal.room_name}</p>
                            </div>
                            <button onClick={() => setEditModal(null)} className="cursor-pointer p-1.5 rounded-lg text-gray-400 hover:bg-gray-100 dark:hover:bg-slate-700 transition-colors">
                                <X size={16} />
                            </button>
                        </div>
                        <form onSubmit={handleEditSubmit} className="p-6 space-y-4">
                            <div>
                                <label className="block text-sm font-bold text-slate-700 dark:text-slate-300 mb-1.5">Sala</label>
                                <div className="relative">
                                    <MapPin size={15} className="absolute left-3 top-1/2 -translate-y-1/2 text-gray-400 pointer-events-none" />
                                    <select
                                        value={editForm.roomId}
                                        onChange={e => setEditForm(f => ({ ...f, roomId: e.target.value }))}
                                        className="cursor-pointer w-full pl-9 pr-4 py-2.5 bg-white dark:bg-slate-700 border border-gray-200 dark:border-slate-600 rounded-xl text-sm text-slate-700 dark:text-slate-200 outline-none focus:ring-2 focus:ring-blue-500/30 focus:border-blue-500 transition-all appearance-none"
                                        required
                                    >
                                        {editRooms.map(r => (
                                            <option key={r.id} value={r.id}>{r.name} (Cap: {r.capacity})</option>
                                        ))}
                                    </select>
                                </div>
                            </div>
                            <DateSelect
                                label="Data"
                                value={editForm.date}
                                onChange={v => setEditForm(f => ({ ...f, date: v }))}
                                required
                            />
                            <div className="grid grid-cols-2 gap-3">
                                <TimeSelect label="Hora Início" value={editForm.startTime} onChange={v => setEditForm(f => ({ ...f, startTime: v }))} required />
                                <TimeSelect label="Hora Fim" value={editForm.endTime} onChange={v => setEditForm(f => ({ ...f, endTime: v }))} min={editForm.startTime || undefined} required />
                            </div>
                            <div>
                                <label className="block text-sm font-bold text-slate-700 dark:text-slate-300 mb-1.5">Motivo</label>
                                <div className="relative">
                                    <AlignLeft size={15} className="absolute left-3 top-3 text-gray-400 pointer-events-none" />
                                    <input
                                        type="text"
                                        value={editForm.purpose}
                                        onChange={e => setEditForm(f => ({ ...f, purpose: e.target.value }))}
                                        placeholder="Ex: Aula de Apoio"
                                        required
                                        className="w-full pl-9 pr-4 py-2.5 bg-white dark:bg-slate-700 border border-gray-200 dark:border-slate-600 rounded-xl text-sm text-slate-700 dark:text-slate-200 outline-none focus:ring-2 focus:ring-blue-500/30 focus:border-blue-500 transition-all"
                                    />
                                </div>
                            </div>
                            <div className="flex gap-3 pt-2">
                                <button type="button" onClick={() => setEditModal(null)}
                                    className="cursor-pointer flex-1 py-2.5 text-sm font-semibold text-gray-600 dark:text-slate-300 border border-gray-200 dark:border-slate-600 rounded-xl hover:bg-gray-50 dark:hover:bg-slate-700 transition-colors">
                                    Cancelar
                                </button>
                                <button type="submit" disabled={editLoading}
                                    className="cursor-pointer flex-1 flex items-center justify-center gap-2 py-2.5 text-sm font-semibold text-white bg-blue-600 hover:bg-blue-700 disabled:opacity-60 rounded-xl transition-colors">
                                    <Save size={14} />
                                    {editLoading ? "A guardar..." : "Guardar Alterações"}
                                </button>
                            </div>
                        </form>
                    </div>
                </div>
            )}
        </Layout>
    );
}
