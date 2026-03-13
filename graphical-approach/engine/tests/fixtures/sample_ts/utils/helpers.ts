// Helper utilities — second file for directory parsing tests.

export function formatDate(date: Date): string {
    return date.toISOString();
}

export const capitalize = (str: string): string => {
    return str.charAt(0).toUpperCase() + str.slice(1);
};
