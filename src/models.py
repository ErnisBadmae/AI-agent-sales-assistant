from pydantic import BaseModel, Field
from typing import Optional

class BrowsingHandoffInput(BaseModel):
    pass

class OrderHandoffInput(BaseModel):
    product_name: str = Field(..., description="Название товара для оформления заказа")

class ContactHandoffInput(BaseModel):
    full_name: str = Field(..., min_length=3, description="ФИО клиента")
    phone: str = Field(..., pattern=r"\+?\d{10,15}", description="Номер телефона клиента")
    email: str

class AddressHandoffInput(BaseModel):
    address: str = Field(..., min_length=5, description="Адрес доставки: город, улица, дом, кв.")

class PaymentHandoffInput(BaseModel):
    order_id: str = Field(..., description="Идентификатор созданного заказа")
    amount: Optional[int] = Field(None, ge=1, description="Сумма к оплате в рублях")