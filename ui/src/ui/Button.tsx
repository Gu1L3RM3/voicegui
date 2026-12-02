import type { ButtonHTMLAttributes, Ref } from "react";

/** The color follows the house rule: `original` acts on the original voice, `clone` on the generated speech. */
export type ButtonVariant = "clone" | "original" | "neutral" | "outline" | "subtle" | "danger";

type Props = ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: ButtonVariant;
  size?: "md" | "lg";
  ref?: Ref<HTMLButtonElement>;
};

export function Button({ variant = "outline", size = "md", className, type = "button", ...rest }: Props) {
  const classes = ["button", `button-${variant}`, size === "lg" && "button-lg", className].filter(Boolean).join(" ");
  return <button type={type} className={classes} {...rest} />;
}
