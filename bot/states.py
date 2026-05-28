from maxapi.context.state_machine import State, StatesGroup


class CreateTicket(StatesGroup):
    choose_teacher = State()
    choose_category = State()
    enter_text = State()
    confirm = State()


class TeacherAnswer(StatesGroup):
    enter_text = State()  # context data: ticket_id (int)


class TeacherClarify(StatesGroup):
    choose_types = State()
    enter_comment = State()


class TeacherClose(StatesGroup):
    choose_outcome = State()
    enter_reject_reason = State()


class StudentClarificationAnswer(StatesGroup):
    enter_text = State()


class ConsultationOffer(StatesGroup):
    enter_slot = State()
    confirm = State()


class ModeratorReassign(StatesGroup):
    choose_teacher = State()
    confirm = State()


class Registration(StatesGroup):
    enter_phone = State()
    enter_full_name = State()
    enter_group = State()


class ChatMessage(StatesGroup):
    enter_text = State()  # context data: ticket_id (int)
