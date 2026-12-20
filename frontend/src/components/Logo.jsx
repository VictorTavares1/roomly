import logoImg from "../assets/logo.png";

export default function Logo({ className = "w-10 h-10" }) {
    return (
        <img src={logoImg} alt="Roomly" className={className} />
    );
}