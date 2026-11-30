"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { api, errorMessage, type AuthResponse } from "@/lib/api";
import { credentialsSchema } from "@/lib/validation";
import { useAuth } from "@/components/providers";
import { z } from "zod";

type Credentials = z.infer<typeof credentialsSchema>;

export default function LoginPage() {
  const router = useRouter();
  const { acceptSession } = useAuth();
  const form = useForm<Credentials>({
    resolver: zodResolver(credentialsSchema),
    defaultValues: { email: "", password: "" },
  });

  async function onSubmit(values: Credentials): Promise<void> {
    try {
      const session: AuthResponse = await api.login(values.email, values.password);
      acceptSession(session.user, session.tokens.access_token, session.tokens.refresh_token);
      router.replace("/trips");
    } catch (error) {
      if (error instanceof Error && "status" in error && error.status === 401) {
        form.setError("root", { message: "Email or password is incorrect." });
      } else {
        form.setError("root", { message: errorMessage(error) });
      }
    }
  }

  return (
    <main className="flex min-h-screen items-center justify-center px-5 py-12">
      <section className="surface w-full max-w-md rounded-3xl p-8 shadow-card">
        <Link className="text-sm font-semibold text-coral" href="/">TRAVELMIND</Link>
        <h1 className="mt-5 text-3xl font-semibold text-ink">Welcome back</h1>
        <p className="mt-2 text-sm text-slate-600">Sign in to pick up where your plans left off.</p>
        <form className="mt-7 space-y-4" onSubmit={form.handleSubmit(onSubmit)}>
          <label className="field-label" htmlFor="email">Email</label>
          <input autoComplete="email" className="field-input" id="email" type="email" {...form.register("email")} />
          {form.formState.errors.email && <p className="field-error">{form.formState.errors.email.message}</p>}
          <label className="field-label" htmlFor="password">Password</label>
          <input autoComplete="current-password" className="field-input" id="password" type="password" {...form.register("password")} />
          {form.formState.errors.password && <p className="field-error">{form.formState.errors.password.message}</p>}
          {form.formState.errors.root && <p className="field-error" role="alert">{form.formState.errors.root.message}</p>}
          <button className="button-primary w-full" disabled={form.formState.isSubmitting} type="submit">
            {form.formState.isSubmitting ? "Signing in…" : "Sign in"}
          </button>
        </form>
        <p className="mt-6 text-sm text-slate-600">
          New to TravelMind? <Link className="font-semibold text-moss underline" href="/register">Create an account</Link>
        </p>
      </section>
    </main>
  );
}
