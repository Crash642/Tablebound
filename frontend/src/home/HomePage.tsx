/** `/` — start page: what to open on which screen, in plain words. */
export function HomePage() {
  const openDisplay = () => window.open('/display', 'tabletop-display', 'popup,width=960,height=540');
  return (
    <div className="home">
      <h1>Tablebound</h1>
      <p className="lead">Карта на столе через проектор — или просто во втором окне, если проектора нет.</p>
      <div className="card play-card">
        <strong>Играть вдвоём без ведущего</strong> — приключение «Сигнал из Чёрной башни» для двух героев за этим компьютером.
        Можно одному за обоих; проектор не обязателен.
        <div><a className="button primary" href="/play" data-testid="open-play">Играть</a></div>
      </div>
      <h3>Вести свою игру</h3>
      <ol className="steps">
        <li>
          <strong>Откройте пульт ведущего</strong> — здесь вы готовите карты, туман, маркеры, сюжет и бросаете кубики.
          <div><a className="button primary" href="/gm" data-testid="open-gm">Открыть пульт ведущего</a></div>
        </li>
        <li>
          <strong>Откройте игровой экран</strong> и перетащите окно на проектор (или второй монитор). Двойной щелчок по
          нему — полноэкранный режим. Без проектора окно можно держать рядом на этом же мониторе.
          <div><button onClick={openDisplay}>Открыть игровой экран</button></div>
        </li>
        <li>
          <strong>Настройте проектор</strong> на вкладке «Проектор»: размер поля в миллиметрах, углы, проверка линейкой.
          Делается один раз — профиль сохраняется.
        </li>
        <li>
          <strong>По желанию — телефон как пульт</strong>: вкладка «Телефон», QR-код. Телефон и компьютер должны быть в одной
          сети Wi‑Fi.
        </li>
      </ol>
      <p className="hint">Всё работает без интернета. Данные хранятся только на этом компьютере (папка data).</p>
    </div>
  );
}
