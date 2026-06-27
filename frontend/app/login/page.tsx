import { LoginForm } from "../../components/LoginForm";

export default function LoginPage() {
  return (
    <main className="login-page">
      <div className="brand-block login-brand">
        <div className="brand-mark">H</div>
        <div>
          <div className="brand">Hinsig</div>
          <div className="brand-subtitle">Revenue Intelligence</div>
        </div>
      </div>
      <div className="title">
        <h1>Login</h1>
        <p>Default development account is prefilled.</p>
      </div>
      <LoginForm />
    </main>
  );
}
