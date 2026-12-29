import { cva, type VariantProps } from "class-variance-authority";
import type { ComponentProps } from "react";
import { cn } from "@/lib/utils";

const button = cva(
  "inline-flex min-h-9 items-center justify-center gap-1.5 rounded-md px-3 text-sm font-medium whitespace-nowrap transition-colors disabled:opacity-40",
  {
    variants: {
      variant: {
        solid: "bg-wing text-white hover:bg-wing/90",
        outline: "border border-line bg-white hover:bg-perch",
        quiet: "hover:bg-perch",
        link: "min-h-0 px-0 text-cere underline underline-offset-2 hover:no-underline",
      },
      size: { default: "", icon: "size-9 px-0" },
    },
    defaultVariants: { variant: "outline", size: "default" },
  },
);

export function Button({
  className,
  variant,
  size,
  ...props
}: ComponentProps<"button"> & VariantProps<typeof button>) {
  return <button type="button" className={cn(button({ variant, size }), className)} {...props} />;
}
