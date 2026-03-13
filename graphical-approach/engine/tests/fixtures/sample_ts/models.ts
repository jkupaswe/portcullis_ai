// Sample TypeScript file for parser tests.
// Exercises: classes, interfaces, enums, functions, methods,
// arrow functions, imports, exports, async, heritage, parameters.

import { EventEmitter } from 'events';
import * as path from 'path';
import defaultExport from './utils/helpers';
import { readFile, writeFile } from 'fs/promises';
import type { Config } from './config';
import './side-effect-module';

export interface Serializable {
    serialize(): string;
    deserialize(data: string): void;
}

export interface Repository<T> extends Serializable {
    findById(id: string): Promise<T | null>;
    save(entity: T): Promise<void>;
}

export enum Status {
    Active = 'ACTIVE',
    Inactive = 'INACTIVE',
    Pending = 'PENDING',
}

export class BaseEntity {
    id: string;
    createdAt: Date;

    constructor(id: string) {
        this.id = id;
        this.createdAt = new Date();
    }

    getId(): string {
        return this.id;
    }
}

export class User extends BaseEntity implements Serializable {
    name: string;
    status: Status;

    constructor(id: string, name: string) {
        super(id);
        this.name = name;
        this.status = Status.Active;
    }

    serialize(): string {
        return JSON.stringify({ id: this.id, name: this.name });
    }

    deserialize(data: string): void {
        const parsed = JSON.parse(data);
        this.name = parsed.name;
    }

    async fetchProfile(url: string): Promise<Record<string, unknown>> {
        const response = await fetch(url);
        return response.json();
    }
}

export function createUser(name: string, id?: string): User {
    return new User(id ?? crypto.randomUUID(), name);
}

export async function loadUsers(filePath: string): Promise<User[]> {
    const data = await readFile(filePath, 'utf-8');
    return JSON.parse(data);
}

export const processUser = (user: User): string => {
    return user.serialize();
};

export const fetchAndProcess = async (url: string, ...extra: string[]): Promise<void> => {
    const response = await fetch(url);
    console.log(response);
};

const internalHelper = (x: number, y: number): number => {
    return x + y;
};

function* generateIds(count: number): Generator<string> {
    for (let i = 0; i < count; i++) {
        yield `id-${i}`;
    }
}
