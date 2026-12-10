import { useState, useRef, useEffect } from "react";
import { X, Send, Bot, MessageSquare, CalendarCheck, Clock, AlignLeft, MapPin } from "lucide-react";
import { reservationService } from "../services/api";
import toast from "react-hot-toast";

const API_BASE = import.meta.env.VITE_API_BASE || "http://localhost:8000";

function getToken() {
    return localStorage.getItem("roomly_token");
}

async function sendMessage(message, history) {
    const res = await fetch(`${API_BASE}/api/assistant/chat`, {
        method: "POST",
        headers: {
            "Content-Type": "application/json",
            "Authorization": `Bearer ${getToken()}`
        },
        body: JSON.stringify({ message, history })
    });
    const text = await res.text();
    try {
        return JSON.parse(text);
    } catch {
        throw new Error("Resposta inválida do servidor.");
    }
}

// "AAAA-MM-DD HH:MM:SS" (hora de Lisboa, como a API devolve) -> "AAAA-MM-DD · HH:MM – HH:MM"
function formatPeriod(start, end) {
    return `${start.slice(0, 10)} · ${start.slice(11, 16)} – ${end.slice(11, 16)}`;
}

const PROPOSAL_RESULT = {
    confirmed: "Reserva feita. Fica pendente até fazeres check-in com o QR Code da sala.",
    cancelled: "Não foi feita nenhuma reserva.",
};

// Proposta de reserva do assistente. O assistente não grava nada: só o botão Confirmar cria a
// reserva, pelo mesmo pedido da página Nova Reserva (o servidor volta a verificar as regras).
function ProposalCard({ proposal, state, error, onConfirm, onCancel }) {
    const busy = state === "saving";
    return (
        <div className="rounded-xl overflow-hidden border border-gray-100 dark:border-slate-600 text-sm">
            <div className="bg-blue-50 dark:bg-blue-900/20 px-3 py-2 flex items-center gap-2 border-b border-blue-100 dark:border-blue-800/40">
                <CalendarCheck size={13} className="text-blue-600 dark:text-blue-400 shrink-0" />
                <span className="font-semibold text-blue-700 dark:text-blue-300">Proposta de reserva</span>
            </div>
            <div className="bg-white dark:bg-slate-700 px-3 py-2.5 flex flex-col gap-1.5 text-gray-600 dark:text-slate-300">
                <div className="flex items-center gap-2">
                    <MapPin size={12} className="shrink-0 text-gray-400" />
                    <span>{proposal.room_name}</span>
                </div>
                <div className="flex items-center gap-2">
                    <Clock size={12} className="shrink-0 text-gray-400" />
                    <span>{formatPeriod(proposal.start_time, proposal.end_time)}</span>
                </div>
                <div className="flex items-center gap-2">
                    <AlignLeft size={12} className="shrink-0 text-gray-400" />
                    <span>{proposal.purpose}</span>
                </div>
            </div>
            {state === "open" || busy ? (
                <div className="flex gap-2 px-3 py-2 bg-gray-50 dark:bg-slate-800 border-t border-gray-100 dark:border-slate-600">
                    <button
                        onClick={onConfirm}
                        disabled={busy}
                        className="flex-1 px-3 py-1.5 rounded-lg text-xs font-semibold bg-blue-500 hover:bg-blue-600 text-white disabled:opacity-50 transition-colors"
                    >
                        {busy ? "A reservar..." : "Confirmar"}
                    </button>
                    <button
                        onClick={onCancel}
                        disabled={busy}
                        className="flex-1 px-3 py-1.5 rounded-lg text-xs font-semibold bg-white dark:bg-slate-700 border border-gray-200 dark:border-slate-600 text-gray-600 dark:text-slate-300 hover:bg-gray-100 dark:hover:bg-slate-600 disabled:opacity-50 transition-colors"
                    >
                        Cancelar
                    </button>
                </div>
            ) : (
                <p className={`px-3 py-2 text-xs border-t border-gray-100 dark:border-slate-600 ${
                    state === "failed" ? "text-red-600 dark:text-red-400" : "text-gray-500 dark:text-slate-400"
                }`}>
                    {state === "failed" ? `Não foi possível reservar: ${error}` : PROPOSAL_RESULT[state]}
                </p>
            )}
        </div>
    );
}

export default function AssistantChat() {
    const [open, setOpen] = useState(false);
    const [messages, setMessages] = useState([
        { role: "assistant", text: "Olá! Sou o teu assistente de reservas.\n\nPodes dizer-me coisas como:\n• \"Reserva a Sala 1 amanhã das 10h às 11h para reunião\"\n• \"Que salas estão disponíveis de manhã?\"\n• \"Existe alguma sala com projetor disponível?\"" }
    ]);
    const [input, setInput] = useState("");
    const [loading, setLoading] = useState(false);
    const bottomRef = useRef(null);
    const inputRef = useRef(null);

    useEffect(() => {
        bottomRef.current?.scrollIntoView({ behavior: "smooth" });
    }, [messages, open]);

    useEffect(() => {
        if (open) setTimeout(() => inputRef.current?.focus(), 150);
    }, [open]);

    const addMessage = (role, text, proposal = null) => {
        setMessages(prev => [...prev, { role, text, proposal, proposalState: proposal ? "open" : null }]);
    };

    const updateMessage = (index, changes) => {
        setMessages(prev => prev.map((msg, i) => (i === index ? { ...msg, ...changes } : msg)));
    };

    const confirmProposal = async (index) => {
        const { proposal } = messages[index];
        updateMessage(index, { proposalState: "saving" });
        try {
            await reservationService.create({
                room_id: proposal.room_id,
                start_time: proposal.start_time,
                end_time: proposal.end_time,
                purpose: proposal.purpose,
            });
            updateMessage(index, { proposalState: "confirmed" });
            toast.success("Reserva criada! Não te esqueças de fazer check-in.");
        } catch (err) {
            updateMessage(index, { proposalState: "failed", proposalError: err.message });
        }
    };

    const handleSend = async () => {
        const text = input.trim();
        if (!text || loading) return;

        setInput("");
        if (inputRef.current) inputRef.current.style.height = "auto";
        const newMessages = [...messages, { role: "user", text }];
        setMessages(newMessages);
        setLoading(true);

        try {
            // O servidor só aceita papel e texto: as propostas nunca voltam no histórico.
            const history = newMessages.slice(1, -1).map(({ role, text }) => ({ role, text }));
            const data = await sendMessage(text, history);
            // Num erro da API vem "mensagem" (por exemplo, muitos pedidos seguidos ao modelo).
            addMessage("assistant", data.message || data.mensagem || "Ocorreu um erro. Tenta novamente.", data.proposal ?? null);
        } catch {
            addMessage("assistant", "Ocorreu um erro. Tenta novamente.");
        } finally {
            setLoading(false);
        }
    };

    const handleKeyDown = (e) => {
        if (e.key === "Enter" && !e.shiftKey) {
            e.preventDefault();
            handleSend();
        }
    };

    return (
        <>
            {/* ── JANELA ── */}
            {open && (
                <div className="fixed bottom-20 right-4 lg:right-6 z-50 w-[calc(100vw-32px)] max-w-[340px] flex flex-col bg-white dark:bg-slate-800 border border-gray-200 dark:border-slate-700 rounded-2xl shadow-xl overflow-hidden">

                    {/* Header */}
                    <div className="flex items-center justify-between px-4 py-3 border-b border-gray-100 dark:border-slate-700">
                        <div className="flex items-center gap-2.5">
                            <div className="w-7 h-7 rounded-lg bg-blue-500 flex items-center justify-center">
                                <Bot size={14} className="text-white" />
                            </div>
                            <div>
                                <p className="text-sm font-semibold text-gray-800 dark:text-slate-100 leading-none">Assistente</p>
                                <p className="text-[10px] text-gray-400 dark:text-slate-500 mt-0.5">Roomly IA</p>
                            </div>
                        </div>
                        <button
                            onClick={() => setOpen(false)}
                            className="text-gray-400 hover:text-gray-600 dark:hover:text-slate-300 transition-colors"
                        >
                            <X size={16} />
                        </button>
                    </div>

                    {/* Mensagens */}
                    <div className="flex flex-col gap-3 h-[340px] overflow-y-auto px-4 py-4 custom-scrollbar">
                        {messages.map((msg, i) => (
                            <div key={i} className={`flex gap-2 ${msg.role === "user" ? "flex-row-reverse" : ""}`}>
                                <div className={`w-6 h-6 rounded-full flex items-center justify-center shrink-0 mt-0.5 ${
                                    msg.role === "assistant" ? "bg-blue-500" : "bg-gray-200 dark:bg-slate-600"
                                }`}>
                                    <Bot size={11} className={msg.role === "assistant" ? "text-white" : "text-gray-500 dark:text-slate-300"} />
                                </div>

                                <div className="flex flex-col gap-2 max-w-[80%]">
                                    <div className={`px-3 py-2 rounded-xl text-sm leading-relaxed whitespace-pre-line ${
                                        msg.role === "assistant"
                                            ? "bg-gray-50 dark:bg-slate-700 text-gray-700 dark:text-slate-200"
                                            : "bg-blue-500 text-white"
                                    }`}>
                                        {msg.text}
                                    </div>
                                    {msg.proposal && (
                                        <ProposalCard
                                            proposal={msg.proposal}
                                            state={msg.proposalState}
                                            error={msg.proposalError}
                                            onConfirm={() => confirmProposal(i)}
                                            onCancel={() => updateMessage(i, { proposalState: "cancelled" })}
                                        />
                                    )}
                                </div>
                            </div>
                        ))}

                        {/* Typing indicator */}
                        {loading && (
                            <div className="flex gap-2">
                                <div className="w-6 h-6 rounded-full bg-blue-500 flex items-center justify-center shrink-0 mt-0.5">
                                    <Bot size={11} className="text-white" />
                                </div>
                                <div className="px-3 py-2.5 rounded-xl bg-gray-50 dark:bg-slate-700 flex items-center gap-1">
                                    {[0, 0.2, 0.4].map((delay, i) => (
                                        <span key={i} className="w-1.5 h-1.5 rounded-full bg-gray-400 dark:bg-slate-400"
                                            style={{ animation: `typingDot 1.2s ease-in-out ${delay}s infinite` }} />
                                    ))}
                                </div>
                            </div>
                        )}
                        <div ref={bottomRef} />
                    </div>

                    {/* Input */}
                    <div className="flex items-end gap-2 px-3 py-3 border-t border-gray-100 dark:border-slate-700">
                        <textarea
                            ref={inputRef}
                            value={input}
                            onChange={e => {
                                setInput(e.target.value);
                                e.target.style.height = "auto";
                                e.target.style.height = Math.min(e.target.scrollHeight, 120) + "px";
                            }}
                            onKeyDown={handleKeyDown}
                            placeholder="Escreve uma mensagem..."
                            rows={1}
                            className="flex-1 text-sm bg-transparent outline-none text-gray-700 dark:text-slate-200 placeholder-gray-400 dark:placeholder-slate-500 resize-none overflow-y-auto leading-relaxed"
                            style={{ maxHeight: "120px" }}
                        />
                        <button
                            onClick={handleSend}
                            disabled={!input.trim() || loading}
                            className="w-8 h-8 rounded-lg bg-blue-500 hover:bg-blue-600 disabled:opacity-30 disabled:cursor-not-allowed flex items-center justify-center transition-colors shrink-0"
                        >
                            <Send size={13} className="text-white" />
                        </button>
                    </div>
                </div>
            )}

            {/* ── BOTÃO FLUTUANTE ── */}
            <button
                onClick={() => setOpen(v => !v)}
                className="fixed bottom-6 right-4 lg:right-6 z-50 w-12 h-12 rounded-full bg-blue-500 hover:bg-blue-600 text-white shadow-lg flex items-center justify-center transition-colors"
            >
                {open ? <X size={18} /> : <MessageSquare size={18} />}
            </button>
        </>
    );
}
