"use client";

import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { useRouter } from "next/navigation";
import { toast } from "sonner";
import { errorMessage, api } from "@/lib/api";
import { tripSchema } from "@/lib/validation";

type TripForm = z.infer<typeof tripSchema>;

export default function NewTripPage() {
  const router = useRouter();
  const form = useForm<z.input<typeof tripSchema>, unknown, TripForm>({
    resolver: zodResolver(tripSchema),
    defaultValues: {
      title: "",
      destination: "",
      origin: "",
      start_date: "",
      end_date: "",
      traveler_count: 1,
      total_budget: "",
      currency: "USD",
      natural_language_request: "",
    },
  });

  async function onSubmit(values: TripForm): Promise<void> {
    try {
      const { natural_language_request: request, ...tripFields } = values;
      const trip = await api.createTrip({
        ...tripFields,
        origin: tripFields.origin || null,
        start_date: tripFields.start_date || null,
        end_date: tripFields.end_date || null,
        total_budget: tripFields.total_budget || null,
        traveler_type: null,
        natural_language_request: request || null,
      });
      const run = await api.plan(
        trip.id,
        request || `Plan a trip to ${trip.destination}`,
      );
      toast.success("Your trip is ready to plan.");
      router.push(`/trips/${trip.id}/live?run=${run.run_id}`);
    } catch (error) {
      form.setError("root", { message: errorMessage(error) });
    }
  }

  return (
    <div className="mx-auto max-w-3xl px-5 py-10">
      <p className="text-sm font-semibold uppercase tracking-[0.18em] text-coral">Start somewhere</p>
      <h1 className="mt-2 text-3xl font-semibold text-ink">Create a trip</h1>
      <p className="mt-2 text-slate-600">Tell us the feeling and the practical details. You can refine the plan later.</p>
      <form className="panel mt-8 space-y-5" onSubmit={form.handleSubmit(onSubmit)}>
        <div>
          <label className="field-label" htmlFor="natural_language_request">What would you love to do?</label>
          <textarea className="field-input min-h-28" id="natural_language_request" placeholder="A relaxed week with local food, art, and a little time outdoors…" {...form.register("natural_language_request")} />
        </div>
        <div className="grid gap-4 sm:grid-cols-2">
          <div>
            <label className="field-label" htmlFor="title">Trip name</label>
            <input className="field-input" id="title" {...form.register("title")} />
          </div>
          <div>
            <label className="field-label" htmlFor="destination">Destination</label>
            <input className="field-input" id="destination" {...form.register("destination")} />
          </div>
          <div>
            <label className="field-label" htmlFor="origin">Starting from</label>
            <input className="field-input" id="origin" {...form.register("origin")} />
          </div>
          <div>
            <label className="field-label" htmlFor="travelers">Travelers</label>
            <input className="field-input" id="travelers" min={1} type="number" {...form.register("traveler_count")} />
          </div>
          <div>
            <label className="field-label" htmlFor="start_date">Start date</label>
            <input className="field-input" id="start_date" type="date" {...form.register("start_date")} />
          </div>
          <div>
            <label className="field-label" htmlFor="end_date">End date</label>
            <input className="field-input" id="end_date" type="date" {...form.register("end_date")} />
          </div>
          <div>
            <label className="field-label" htmlFor="total_budget">Total budget</label>
            <input className="field-input" id="total_budget" inputMode="decimal" {...form.register("total_budget")} />
          </div>
          <div>
            <label className="field-label" htmlFor="currency">Currency</label>
            <input className="field-input uppercase" id="currency" maxLength={3} {...form.register("currency")} />
          </div>
        </div>
        {form.formState.errors.root && <p className="field-error" role="alert">{form.formState.errors.root.message}</p>}
        <div className="flex justify-end">
          <button className="button-primary" disabled={form.formState.isSubmitting} type="submit">
            {form.formState.isSubmitting ? "Creating and planning…" : "Create and plan"}
          </button>
        </div>
      </form>
    </div>
  );
}
