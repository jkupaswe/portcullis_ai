# Step 03: Theme System

## Objective

Implement light/dark/system theme support with localStorage persistence and a theme toggle dropdown in the dashboard header.

## Architecture

```
src/
├── contexts/
│   └── theme-context.tsx      # ThemeProvider and useTheme hook
├── components/
│   └── theme-toggle.tsx       # Dropdown menu for theme selection
```

## Implementation

### 1. Create Theme Context (`src/contexts/theme-context.tsx`)

```tsx
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useState,
  type ReactNode,
} from "react";

/**
 * Available theme options for the application.
 * - "light": Forces light mode
 * - "dark": Forces dark mode
 * - "system": Follows OS preference
 */
export type Theme = "light" | "dark" | "system";

/** The resolved theme after system preference is applied */
export type ResolvedTheme = "light" | "dark";

interface ThemeContextValue {
  /** The user's selected theme preference */
  theme: Theme;
  /** The actual theme being displayed (resolves "system" to light/dark) */
  resolvedTheme: ResolvedTheme;
  /** Update the theme preference */
  setTheme: (theme: Theme) => void;
}

const ThemeContext = createContext<ThemeContextValue | undefined>(undefined);

/** localStorage key for persisting theme preference */
const THEME_STORAGE_KEY = "portcullis-theme";

/** Default theme when no preference is stored */
const DEFAULT_THEME: Theme = "system";

/**
 * Determines the system's preferred color scheme.
 * @returns "dark" if the system prefers dark mode, "light" otherwise
 */
function getSystemTheme(): ResolvedTheme {
  if (typeof window === "undefined") return "light";
  return window.matchMedia("(prefers-color-scheme: dark)").matches
    ? "dark"
    : "light";
}

/**
 * Resolves a theme preference to an actual theme.
 * @param theme - The theme preference ("light", "dark", or "system")
 * @returns The resolved theme ("light" or "dark")
 */
function resolveTheme(theme: Theme): ResolvedTheme {
  if (theme === "system") {
    return getSystemTheme();
  }
  return theme;
}

/**
 * Retrieves the stored theme from localStorage.
 * @returns The stored theme or the default theme if none is stored
 */
function getStoredTheme(): Theme {
  if (typeof window === "undefined") return DEFAULT_THEME;
  const stored = localStorage.getItem(THEME_STORAGE_KEY);
  if (stored === "light" || stored === "dark" || stored === "system") {
    return stored;
  }
  return DEFAULT_THEME;
}

interface ThemeProviderProps {
  children: ReactNode;
}

/**
 * Provides theme context to the application.
 * Handles theme persistence, system preference detection, and DOM updates.
 *
 * @example
 * ```tsx
 * <ThemeProvider>
 *   <App />
 * </ThemeProvider>
 * ```
 */
export function ThemeProvider({ children }: ThemeProviderProps) {
  const [theme, setThemeState] = useState<Theme>(DEFAULT_THEME);
  const [resolvedTheme, setResolvedTheme] = useState<ResolvedTheme>("light");

  // Initialize theme from localStorage on mount
  useEffect(() => {
    const stored = getStoredTheme();
    setThemeState(stored);
    setResolvedTheme(resolveTheme(stored));
  }, []);

  // Apply theme class to document root
  useEffect(() => {
    const root = document.documentElement;
    root.classList.remove("light", "dark");
    root.classList.add(resolvedTheme);
  }, [resolvedTheme]);

  // Listen for system preference changes when theme is "system"
  useEffect(() => {
    if (theme !== "system") return;

    const mediaQuery = window.matchMedia("(prefers-color-scheme: dark)");
    
    const handleChange = (event: MediaQueryListEvent) => {
      setResolvedTheme(event.matches ? "dark" : "light");
    };

    mediaQuery.addEventListener("change", handleChange);
    return () => mediaQuery.removeEventListener("change", handleChange);
  }, [theme]);

  const setTheme = useCallback((newTheme: Theme) => {
    setThemeState(newTheme);
    setResolvedTheme(resolveTheme(newTheme));
    localStorage.setItem(THEME_STORAGE_KEY, newTheme);
  }, []);

  return (
    <ThemeContext.Provider value={{ theme, resolvedTheme, setTheme }}>
      {children}
    </ThemeContext.Provider>
  );
}

/**
 * Hook to access the current theme and theme setter.
 *
 * @throws Error if used outside of ThemeProvider
 *
 * @example
 * ```tsx
 * const { theme, resolvedTheme, setTheme } = useTheme();
 * ```
 */
export function useTheme(): ThemeContextValue {
  const context = useContext(ThemeContext);
  if (context === undefined) {
    throw new Error("useTheme must be used within a ThemeProvider");
  }
  return context;
}
```

### 2. Create Theme Toggle Component (`src/components/theme-toggle.tsx`)

```tsx
import { Moon, Sun, Monitor } from "lucide-react";

import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { useTheme, type Theme } from "@/contexts/theme-context";

/** Configuration for each theme option in the dropdown */
const THEME_OPTIONS: Array<{
  value: Theme;
  label: string;
  icon: typeof Sun;
}> = [
  { value: "light", label: "Light", icon: Sun },
  { value: "dark", label: "Dark", icon: Moon },
  { value: "system", label: "System", icon: Monitor },
];

/**
 * A dropdown menu button for selecting the application theme.
 * Displays the current theme's icon and allows switching between
 * light, dark, and system themes.
 *
 * @example
 * ```tsx
 * <ThemeToggle />
 * ```
 */
export function ThemeToggle() {
  const { theme, setTheme } = useTheme();

  // Get the icon for the current theme
  const currentOption = THEME_OPTIONS.find((opt) => opt.value === theme);
  const CurrentIcon = currentOption?.icon ?? Monitor;

  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button 
          variant="ghost" 
          size="icon" 
          aria-label="Toggle theme"
          data-testid="theme-toggle-button"
        >
          <CurrentIcon className="h-5 w-5" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" data-testid="theme-menu">
        {THEME_OPTIONS.map(({ value, label, icon: Icon }) => (
          <DropdownMenuItem
            key={value}
            onClick={() => setTheme(value)}
            className={theme === value ? "bg-accent" : ""}
            data-testid={`theme-option-${value}`}
          >
            <Icon className="mr-2 h-4 w-4" />
            <span>{label}</span>
          </DropdownMenuItem>
        ))}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
```

### 3. Update Root Layout (`src/routes/__root.tsx`)

Wrap the app with ThemeProvider:

```tsx
import { ThemeProvider } from "@/contexts/theme-context";

// In RootDocument component:
function RootDocument({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" suppressHydrationWarning>
      <head>
        <HeadContent />
        {/* Inline script to prevent flash of wrong theme */}
        <script
          dangerouslySetInnerHTML={{
            __html: `
              (function() {
                const stored = localStorage.getItem('portcullis-theme');
                let theme = stored || 'system';
                if (theme === 'system') {
                  theme = window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
                }
                document.documentElement.classList.add(theme);
              })();
            `,
          }}
        />
      </head>
      <body className="bg-background text-foreground">
        <ThemeProvider>
          {children}
        </ThemeProvider>
        {/* ... devtools ... */}
        <Scripts />
      </body>
    </html>
  );
}
```

## Data Test IDs for Playwright

The following `data-testid` attributes are added for testing:

| Element | Test ID |
|---------|---------|
| Theme toggle button | `theme-toggle-button` |
| Theme dropdown menu | `theme-menu` |
| Light theme option | `theme-option-light` |
| Dark theme option | `theme-option-dark` |
| System theme option | `theme-option-system` |

## Side Effects

1. **SSR Hydration** — The `suppressHydrationWarning` on `<html>` prevents React warnings when the server-rendered theme differs from client
2. **Flash Prevention** — The inline script runs before React hydrates, preventing a flash of wrong theme
3. **localStorage Access** — Safe guards for SSR where `window` is undefined

## Verification Checklist

- [ ] Theme toggle appears and cycles through light/dark/system
- [ ] Theme persists across page refreshes
- [ ] System theme follows OS preference changes in real-time
- [ ] No flash of wrong theme on page load
- [ ] No hydration warnings in console
- [ ] All data-testid attributes are present

## Prompt for Implementation

```
Create a theme system for the Portcullis dashboard with light/dark/system support.

1. Create src/contexts/theme-context.tsx with:
   - ThemeProvider component
   - useTheme hook returning { theme, resolvedTheme, setTheme }
   - localStorage persistence with key "portcullis-theme"
   - System preference detection via matchMedia
   - Real-time updates when system preference changes

2. Create src/components/theme-toggle.tsx with:
   - Dropdown menu using shadcn DropdownMenu
   - Three options: Light (Sun icon), Dark (Moon icon), System (Monitor icon)
   - Highlights current selection
   - Add data-testid attributes for Playwright testing:
     - theme-toggle-button on the trigger button
     - theme-menu on the dropdown content
     - theme-option-{light|dark|system} on each menu item

3. Update src/routes/__root.tsx to:
   - Wrap content with ThemeProvider
   - Add suppressHydrationWarning to <html>
   - Add inline script to prevent theme flash

Follow the TSDoc requirements and use THEME_OPTIONS constant array instead of inline config.
```
