import { useState, useEffect } from "react";
import { User, Lock, Shield, Save } from "lucide-react";
import toast from "react-hot-toast";
import Layout from "../components/Layout";
import Input from "../components/Input";
import Button from "../components/Button";
import { userService, authService } from "../services/api";
import { useAuth } from "../context/AuthContext";
import { translateMessage } from "../utils/translations";
import { PASSWORD_HINT, PASSWORD_MAX_LENGTH, passwordLengthError } from "../utils/passwords";

export default function Settings() {
    const { user, updateUser } = useAuth();

    const [activeTab, setActiveTab] = useState("profile");
    const [name, setName] = useState("");
    const [email, setEmail] = useState("");
    const [profilePassword, setProfilePassword] = useState("");
    const [currentPassword, setCurrentPassword] = useState("");
    const [newPassword, setNewPassword] = useState("");
    const [confirmPassword, setConfirmPassword] = useState("");
    const [loading, setLoading] = useState(false);

    useEffect(() => {
        if (user) {
            setName(user.name || "");
            setEmail(user.email || "");
        }
    }, [user]);

    // O email serve para entrar na conta: para o mudar, o servidor pede a palavra-passe atual.
    const emailChanged = Boolean(user) && email.trim().toLowerCase() !== (user.email || "").toLowerCase();

    const handleUpdateProfile = async (e) => {
        e.preventDefault();
        setLoading(true);

        try {
            const res = await userService.updateProfile({
                name,
                email,
                ...(emailChanged && { current_password: profilePassword }),
            });
            toast.success("Perfil atualizado com sucesso!");
            setProfilePassword("");
            if (res.user) updateUser(res.user);
        } catch (error) {
            // A API explica o motivo (ex.: falta a palavra-passe atual, email em uso).
            toast.error(translateMessage(error.message) || "Erro ao atualizar perfil.");
        } finally {
            setLoading(false);
        }
    };

    const handleUpdatePassword = async (e) => {
        e.preventDefault();

        if (newPassword !== confirmPassword) {
            toast.error("As novas palavras-passe não coincidem!");
            return;
        }
        const passwordError = passwordLengthError(newPassword);
        if (passwordError) {
            toast.error(passwordError);
            return;
        }

        setLoading(true);
        try {
            await authService.updatePassword({
                current_password: currentPassword,
                new_password: newPassword
            });
            toast.success("Palavra-passe alterada!");
            setCurrentPassword("");
            setNewPassword("");
            setConfirmPassword("");
        } catch (error) {
            // A API explica o motivo (ex.: palavra-passe atual errada, nova demasiado comum).
            toast.error(translateMessage(error.message) || "Erro ao mudar palavra-passe.");
        } finally {
            setLoading(false);
        }
    };

    return (
        <Layout>
            <h1 className="text-3xl font-bold text-gray-800 dark:text-slate-200 mb-6">Definições </h1>

            <div className="flex flex-col lg:flex-row gap-6">

                {/* MENU LATERAL */}
                <div className="w-full lg:w-56 flex flex-col gap-2 lg:shrink-0">
                    <button
                        onClick={() => setActiveTab("profile")}
                        className={`flex items-center gap-3 px-4 py-3 rounded-xl transition-all font-medium text-left
                        ${activeTab === "profile" ? "bg-white dark:bg-slate-800 text-blue-600 shadow-sm border border-blue-100 dark:border-slate-600" : "text-gray-500 dark:text-slate-400 hover:bg-white dark:hover:bg-slate-800 hover:text-gray-700"}`}
                    >
                        <User size={20} /> Meu Perfil
                    </button>
                    <button
                        onClick={() => setActiveTab("security")}
                        className={`flex items-center gap-3 px-4 py-3 rounded-xl transition-all font-medium text-left
                        ${activeTab === "security" ? "bg-white dark:bg-slate-800 text-blue-600 shadow-sm border border-blue-100 dark:border-slate-600" : "text-gray-500 dark:text-slate-400 hover:bg-white dark:hover:bg-slate-800 hover:text-gray-700"}`}
                    >
                        <Lock size={20} /> Segurança
                    </button>
                </div>

                {/* CONTEÚDO */}
                <div className="flex-1 bg-white dark:bg-slate-800 p-5 md:p-8 rounded-3xl shadow-sm border border-gray-100 dark:border-slate-700 min-h-[400px] transition-colors overflow-hidden">

                    {/* ABA PERFIL */}
                    {activeTab === "profile" && (
                        <div className="animate-fadeIn">
                            <div className="flex items-center gap-6 mb-8 border-b border-gray-100 dark:border-slate-700 pb-6">
                                <div className="w-20 h-20 rounded-full bg-gray-200 dark:bg-slate-700 flex items-center justify-center shrink-0">
                                    <User size={36} className="text-gray-400 dark:text-slate-500" />
                                </div>
                                <div>
                                    <h2 className="text-xl font-bold text-gray-800 dark:text-slate-200">{user?.name}</h2>
                                    <p className="text-gray-500 dark:text-slate-400 text-sm">{user?.email}</p>
                                </div>
                            </div>

                            <form onSubmit={handleUpdateProfile} className="space-y-6 max-w-lg">
                                <Input label="Nome de Exibição" value={name} onChange={setName} icon={User} />
                                <Input label="Email" type="email" value={email} onChange={setEmail} icon={User} />
                                {emailChanged && (
                                    <Input
                                        label="Palavra-passe atual (para mudar o email)"
                                        type="password"
                                        value={profilePassword}
                                        onChange={setProfilePassword}
                                        icon={Lock}
                                        maxLength={PASSWORD_MAX_LENGTH}
                                        autoComplete="current-password"
                                        required
                                    />
                                )}
                                <div className="pt-4">
                                    <Button type="submit" variant="primary" isLoading={loading}>
                                        <Save size={18} /> Guardar Alterações
                                    </Button>
                                </div>
                            </form>
                        </div>
                    )}

                    {/* ABA SEGURANÇA */}
                    {activeTab === "security" && (
                        <div className="animate-fadeIn">
                            <h2 className="text-xl font-bold text-gray-800 dark:text-slate-200 mb-2">Alterar Palavra-passe</h2>
                            <p className="text-gray-500 dark:text-slate-400 mb-8 text-sm">{PASSWORD_HINT}</p>

                            <form onSubmit={handleUpdatePassword} className="space-y-6 max-w-lg">
                                <Input label="Palavra-passe Atual" type="password" value={currentPassword} onChange={setCurrentPassword} icon={Lock} maxLength={PASSWORD_MAX_LENGTH} autoComplete="current-password" required />
                                <hr className="border-gray-100 dark:border-slate-700" />
                                <Input label="Nova Palavra-passe" type="password" value={newPassword} onChange={setNewPassword} icon={Shield} maxLength={PASSWORD_MAX_LENGTH} autoComplete="new-password" required />
                                <Input label="Confirmar Nova Palavra-passe" type="password" value={confirmPassword} onChange={setConfirmPassword} icon={Shield} maxLength={PASSWORD_MAX_LENGTH} autoComplete="new-password" required />
                                <Button type="submit" variant="primary" isLoading={loading} className="mt-4 w-full">
                                    Atualizar Palavra-passe
                                </Button>
                            </form>
                        </div>
                    )}
                </div>
            </div>
        </Layout>
    );
}