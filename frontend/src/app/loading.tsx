import { Loading } from "@/components/primitives";
export default function RouteLoading() {
  return (
    <div className="grid min-h-[45vh] place-items-center">
      <Loading label="Loading GradeLLM" />
    </div>
  );
}
