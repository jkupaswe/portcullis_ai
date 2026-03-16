// TSX file — tests that the TSX grammar is used for .tsx/.jsx files.

import { User } from './models';

interface Props {
    user: User;
    onSave: (user: User) => void;
}

export class UserCard {
    render(props: Props): string {
        return `<div>${props.user.name}</div>`;
    }
}

export const UserBadge = (props: Props): string => {
    return `<span>${props.user.name}</span>`;
};
