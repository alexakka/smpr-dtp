"""Запуск планувальника змін: `python run_scheduler.py`.

Працює окремим процесом поряд зі Streamlit-застосунком. На початку кожної зміни
(00:00, 06:00, 12:00, 18:00 за київським часом) формує та зберігає план і
записує сповіщення в журнал.
"""
import logging

from dtp.scheduler import build_scheduler, shift_job
from dtp.service import DispatchService

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    service = DispatchService()
    shift_job(service)  # наздоганяємо поточну зміну, якщо старт посеред неї
    print("Планувальник запущено. Для зупинки натисніть Ctrl+C.")
    try:
        build_scheduler(service).start()
    except (KeyboardInterrupt, SystemExit):
        print("Планувальник зупинено.")
