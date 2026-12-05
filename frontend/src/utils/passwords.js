// A regra das palavras-passe novas (decisão D5) vive no servidor, em
// backend/app/services/passwords.py, que também recusa as comuns e previsíveis.
// Aqui só se avisa mais cedo do comprimento, com os mesmos números e a mesma explicação.
export const PASSWORD_MIN_LENGTH = 15;
export const PASSWORD_MAX_LENGTH = 128;
export const PASSWORD_HINT =
    "Pelo menos 15 caracteres. Uma frase fácil de lembrar funciona bem: não precisas de números nem de símbolos.";

export function passwordLengthError(password) {
    // Conta caracteres como o servidor (um emoji é um carácter, e não dois).
    const length = [...password].length;
    if (length < PASSWORD_MIN_LENGTH) {
        return `A palavra-passe tem de ter pelo menos ${PASSWORD_MIN_LENGTH} caracteres. Uma frase fácil de lembrar funciona bem.`;
    }
    if (length > PASSWORD_MAX_LENGTH) {
        return `A palavra-passe pode ter no máximo ${PASSWORD_MAX_LENGTH} caracteres.`;
    }
    return null;
}
