import { useEffect, useRef } from "react";

const API_BASE = import.meta.env.VITE_API_BASE || "http://localhost:8000";
const RECONNECT_MS = 5000;

/**
 * Abre uma ligação SSE e chama onUpdate(entidadesAlteradas[]) sempre que o servidor
 * avisa que alguma das entidades observadas mudou.
 *
 * O EventSource não consegue enviar cabeçalhos, por isso pede-se primeiro um bilhete de
 * 30 segundos (com o token normal) e só o bilhete vai no endereço, nunca o token da sessão.
 *
 * @param {string[]} watch - entidades a observar: ['reservations','rooms','reports']
 * @param {function} onUpdate - callback chamado quando há mudanças
 */
export function useSSE(watch, onUpdate) {
    const onUpdateRef = useRef(onUpdate);
    onUpdateRef.current = onUpdate;
    const watchRef = useRef(watch);
    watchRef.current = watch;

    useEffect(() => {
        let stopped = false;
        let source;
        let timer;
        let reconnecting = false;

        async function connect() {
            const token = localStorage.getItem("roomly_token");
            if (!token || stopped) return;

            try {
                const res = await fetch(`${API_BASE}/api/events/ticket`, {
                    method: "POST",
                    headers: { Authorization: `Bearer ${token}` },
                });
                // Sessão inválida: os outros pedidos tratam de levar o utilizador ao login.
                if (res.status === 401 || res.status === 403) return;
                if (!res.ok) throw new Error("ticket");
                const { ticket } = await res.json();
                if (stopped) return;

                source = new EventSource(`${API_BASE}/api/events?ticket=${encodeURIComponent(ticket)}`);
            } catch {
                timer = setTimeout(connect, RECONNECT_MS);
                return;
            }

            source.addEventListener("connected", () => {
                // Pode ter havido mudanças enquanto a ligação esteve em baixo.
                if (reconnecting) onUpdateRef.current([]);
                reconnecting = false;
            });

            source.addEventListener("update", (e) => {
                try {
                    const changed = JSON.parse(e.data).changed || [];
                    if (watchRef.current.some((entity) => changed.includes(entity))) {
                        onUpdateRef.current(changed);
                    }
                } catch {
                    // Mensagem inesperada: ignora.
                }
            });

            source.addEventListener("error", () => {
                // Fecha e pede um bilhete novo; o servidor também termina a ligação de tempos a tempos.
                source.close();
                reconnecting = true;
                timer = setTimeout(connect, RECONNECT_MS);
            });
        }

        connect();

        return () => {
            stopped = true;
            clearTimeout(timer);
            if (source) source.close();
        };
    }, []);
}
