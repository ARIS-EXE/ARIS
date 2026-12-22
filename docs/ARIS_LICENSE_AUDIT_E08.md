### 22.12.2026 — проверка wheel-пакетов (E08)

Доказательство: предоставленный разработчиком `evidence_1.3.0/wheel_audit/summary.txt`. Проверено 99 нативных файлов в `_internal`: MATCH 70, DIFFERENT 2, NOT_IN_SELECTED_WHEELS 27. Это не проверка всех распространяемых файлов. Аудитор сверил приведённые SHA-256 с опубликованными PyPI для точных Windows x64 wheel: все четыре совпадают.

| Wheel | SHA-256 | Источник |
|---|---|---|
| `numpy-2.5.5-cp314-cp314-win_amd64.whl` | `20145b11776d2f7570cd61351b156a51d3a341822282095baa819d87272bc710` | https://pypi.org/project/numpy/2.5.5/ |
| `pyside6_addons-6.11.2-cp310-abi3-win_amd64.whl` | `f449ea4431da20e7b86752cca8d166f93434516fe417f981c27e5f8e1b554407` | https://pypi.org/project/PySide6-Addons/6.11.2/ |
| `pyside6_essentials-6.11.2-cp310-abi3-win_amd64.whl` | `c8a29def77032773a30879f7f24415b5395ad08592d147c170824ef4c735dfc1` | https://pypi.org/project/PySide6-Essentials/6.11.2/ |
| `shiboken6-6.11.2-cp310-abi3-win_amd64.whl` | `6ab0eba1c904455df621f9a6df3ca2bb896bab8670572d2bc4e37804ae91f19a` | https://pypi.org/project/shiboken6/6.11.2/ |

- E08 PASS в пределах совпавших 70 файлов и четырёх хешей wheel. В частности совпадают OpenBLAS, переименованная MSVCP140 NumPy, Mesa `opengl32sw.dll`, Qt6Pdf.dll, qpdf.dll, перечисленные Runtime в PySide6 и Shiboken6. Хеши подтверждают идентичность файлов, а не право распространения.
- N01 PARTIAL: в исходном wheel `numpy-2.5.5.dist-info/licenses/LICENSE.txt` найдены ключевые слова OpenBLAS, LAPACK, GCC Runtime Library Exception, NumPy Developers и libgfortran. Восстановить этот файл из `wheel_audit/originals/numpy-2.5.5-cp314-cp314-win_amd64.whl/` без редактирования, сверить SHA-256 и прочитать полные уведомления. Проверить применимость исключения GCC и требования к источникам; наличие ключевых слов не равно полноте уведомлений.
- M01 PARTIAL: происхождение DLL из официального wheel подтверждено. Уточнить версию Mesa/LLVM и относящиеся к конкретному бинарнику полные уведомления.
- V01 PARTIAL: Runtime из NumPy/PySide6/Shiboken6 идентифицирован. Корневые `VCRUNTIME140.dll` и `VCRUNTIME140_1.dll` отличаются от выбранных wheel; проверить совпадение с базовым Python. Visual Studio Installer не найден; право на дальнейшее распространение всех версий не подтверждено. Ссылки: https://learn.microsoft.com/en-us/cpp/windows/redistributing-visual-cpp-files и https://learn.microsoft.com/en-us/visualstudio/releases/2026/redistribution .
- Q01 PARTIAL: сопоставление официальных wheel и совпавших файлов выполнено. Не закрыты полное соответствие исходников и CI-конфигурации, сторонние зависимости и доступ получателям к необходимым исходникам.
- O01 OPEN: классифицировать 27 файлов вне выбранных wheel, проверить полный состав сборки и лицензионные условия. Q02, T01 и R01 остаются открытыми.

Следующее действие: восстановление оригинального файла лицензии NumPy и проверка 29 несовпавших/неидентифицированных файлов. Сохранить `summary.txt`, `wheels.csv`, `native_comparison.csv`, `notices.csv` и оригинальные wheel вне рабочего дерева. Документы конечного пользователя ещё не обновлены. Установщик-кандидат не изменён. Решение: HOLD.
