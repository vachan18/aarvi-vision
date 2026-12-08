import { cva, type VariantProps } from 'class-variance-authority';
import { forwardRef, type ButtonHTMLAttributes } from 'react';

import { cn } from '@/lib/cn';

export const buttonVariants = cva(
  [
    'inline-flex shrink-0 items-center justify-center gap-2 rounded-md font-semibold whitespace-nowrap select-none',
    // Press: a 90ms settle on the Signature curve (docs/design-architecture.md, Motion).
    'transition-[background-color,border-color,color,transform] duration-[90ms] ease-standard active:scale-[0.97]',
    'disabled:cursor-not-allowed disabled:opacity-50 disabled:active:scale-100',
    '[&_svg]:size-5 [&_svg]:shrink-0',
  ],
  {
    variants: {
      variant: {
        // Marigold with an ink label; the inner bottom shade keeps its edge visible on the warm ground.
        primary:
          'bg-accent font-bold text-on-accent shadow-[inset_0_-2px_0_rgba(0,0,0,0.12)] hover:bg-accent-hover',
        secondary: 'border border-border-2 bg-raised text-text hover:border-border-3 hover:bg-subtle',
        ghost: 'text-text-2 hover:bg-hover hover:text-text',
        danger: 'bg-danger font-bold text-text-inverse hover:opacity-90',
      },
      size: {
        // 48px is the smallest target in Care (S1 #190); sm only tightens the padding.
        sm: 'h-12 px-3.5 text-sm',
        md: 'h-12 px-4 text-base',
        lg: 'h-14 px-5 text-md',
        icon: 'size-12 p-0',
      },
    },
    defaultVariants: { variant: 'secondary', size: 'md' },
  },
);

export interface ButtonProps
  extends ButtonHTMLAttributes<HTMLButtonElement>, VariantProps<typeof buttonVariants> {}

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  { className, variant, size, type = 'button', ...props },
  ref,
) {
  return (
    <button ref={ref} type={type} className={cn(buttonVariants({ variant, size }), className)} {...props} />
  );
});

export interface IconButtonProps extends Omit<ButtonProps, 'size' | 'children'> {
  /** Required: an icon-only button needs an accessible name. */
  label: string;
  icon: React.ReactNode;
}

export const IconButton = forwardRef<HTMLButtonElement, IconButtonProps>(function IconButton(
  { label, icon, variant = 'ghost', className, ...props },
  ref,
) {
  return (
    <Button
      ref={ref}
      variant={variant}
      size="icon"
      aria-label={label}
      title={label}
      className={className}
      {...props}
    >
      <span aria-hidden="true" className="contents">
        {icon}
      </span>
    </Button>
  );
});
