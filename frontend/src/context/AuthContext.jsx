import { createContext, useState, useContext } from "react";
import { authService } from "../services/api";

const AuthContext = createContext({});

// Ao abrir a app, recupera o login guardado. Corre uma vez, no estado inicial: assim o utilizador
// é conhecido logo no primeiro render (antes, um efeito preenchia-o e obrigava a um segundo).
function readStoredUser() {
    const storedUser = localStorage.getItem("roomly_user");
    const storedToken = localStorage.getItem("roomly_token");
    if (storedUser && storedToken) {
        try {
            return JSON.parse(storedUser);
        } catch (error) {
            console.error("Erro ao ler dados", error);
        }
    }
    // Se falta um dos dois (ou não se consegue ler), limpa ambos
    localStorage.removeItem("roomly_user");
    localStorage.removeItem("roomly_token");
    return null;
}

export function AuthProvider({ children }) {
    const [user, setUser] = useState(readStoredUser);
    const [loading, setLoading] = useState(false);

    const login = async (email, password) => {
        const res = await authService.login(email, password);
        if (res.status === "sucesso" && res.user && res.token) {
            setUser(res.user);
            localStorage.setItem("roomly_user", JSON.stringify(res.user));
            localStorage.setItem("roomly_token", res.token);
            return true;
        }
        throw new Error(res.mensagem || "Erro ao entrar");
    };

    const logout = () => {
        setLoading(true);
        setUser(null);
        localStorage.removeItem("roomly_user");
        localStorage.removeItem("roomly_token");

        setTimeout(() => {
            window.location.href = "/";
        }, 100);
    };

    // Atualiza os dados do utilizador no contexto (ex: após editar perfil)
    const updateUser = (updatedUser) => {
        if (updatedUser) {
            setUser(updatedUser);
            localStorage.setItem("roomly_user", JSON.stringify(updatedUser));
        }
    };

    return (
        <AuthContext.Provider value={{ user, login, logout, updateUser, loading }}>
            {!loading && children}
        </AuthContext.Provider>
    );
}

export const useAuth = () => useContext(AuthContext);