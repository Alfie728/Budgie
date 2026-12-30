import { Button as Base } from "@ui-sdk/react/button";
import { cva, type VariantProps } from "class-variance-authority";
import type { ComponentProps } from "react";
import { cn } from "@/lib/utils";

const button = cva(
  "inline-flex min-h-10 items-center justify-center gap-1.5 rounded-xs px-3 text-sm font-medium transition-colors data-disabled:cursor-default data-disabled:opacity-40 pointer-coarse:min-h-11",
  {
    variants: {
      variant: {
        outline: "border border-edge hover:bg-pick active:bg-bubble",
        quiet: "hover:bg-pick active:bg-bubble data-disabled:hover:bg-transparent",
      },
      size: { default: "", icon: "size-10 shrink-0 px-0 pointer-coarse:size-11" },
    },
    defaultVariants: { variant: "outline", size: "default" },
  },
);

export function Button({
  className,
  variant,
  size,
  ...props
}: Omit<ComponentProps<typeof Base>, "className"> &
  VariantProps<typeof button> & { className?: string }) {
  return <Base className={cn(button({ variant, size }), className)} {...props} />;
}
