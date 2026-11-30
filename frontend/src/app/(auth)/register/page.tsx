"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { useAuth } from "@/components/providers";
import { api, errorMessage, type AuthResponse } from "@/lib/api";

const registerSchema = z.object({
  full_name: z.string().min(1).max(200),
  email: z.email(),
  password: z.string().min(8),
});
type Registration = z.infer<typeof registerSchema>;

export default function RegisterPage() {
  const router = useRouter();
  const { acceptSession } = useAuth();
  const form = useForm<Registration>({
    resolver: zodResolver(registerSchema),
    defaultValues: { full_name: "", email: "", password: "" },
  });

  async function onSubmit(values: Registration): Promise<void> {
    try {
      const session: AuthResponse = await api.register(values);
      acceptSession(session.user, session.tokens.access_token, session.tokens.refresh_token);
      router.replace("/trips");
    } catch (error) {
      form.setError("root", {
        message:
          error instanceof Error && "status" in error && error.status === 409
            ? "Unable to create account. Check the details or sign in."
            : errorMessage(error),
      });
    }
  }

  return (
    <main className="flex min-h-screen items-center justify-center px-5 py-12">
      <section className="surface w-full max-w-md rounded-3xl p-8 shadow-card">
        <Link className="text-sm font-semibold text-coral" href="/">TRAVELMIND</Link>
        <h1 className="mt-5 text-3xl font-semibold text-ink">Create your account</h1>
        <p className="mt-2 text-sm text-slate-600">A thoughtful plan starts with the details that matter to you.</p>
        <form className="mt-7 space-y-4" onSubmit={form.handleSubmit(onSubmit)}>
          <label className="field-label" htmlFor="full_name">Full name</label>
          <input autoComplete="name" className="field-input" id="full_name" {...form.register("full_name")} />
          <label className="field-label" htmlFor="email">Email</label>
          <input autoComplete="email" className="field-input" id="email" type="email" {...form.register("email")} />
          <label className="field-label" htmlFor="password">Password</label>
          <input autoComplete="new-password" className="field-input" id="password" type="password" {...form.register("password")} />
          {form.formState.errors.root && <p className="field-error" role="alert">{form.formState.errors.root.message}</p>}
          <button className="button-primary w-full" disabled={form.formState.isSubmitting} type="submit">
            {form.formState.isSubmitting ? "Creating account…" : "Create account"}
          </button>
        </form>
        <p className="mt-6 text-sm text-slate-600">
          Already registered? <Link className="font-semibold text-moss underline" href="/login">Sign in</Link>
        </p>
      </section>
    </main>
  );
}
