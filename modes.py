MODES = (
    ('uptime', 'Аптайм сверху'),
    ('classic', 'Классический'),
    ('compact', 'Только приложение'),
)


def lines(mode, name, uptime, duration):
    if mode == 'uptime':
        return uptime, name[:128]
    if mode == 'compact':
        return name[:128], None
    return f'{name[:96]} · {uptime}'[:128], f'В приложении: {duration}'
